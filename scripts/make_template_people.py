"""The people of the template previews (0.8.7): a still by RealVisXL V5 Lightning, then movement by Wan 2.2 TI2V 5B Turbo.
Nobody in them is real. Who is where: scripts/template_people.json. Runs on the processor (fast only with AMX: about one
minute for a still and ten for a moving picture).

    python scripts/make_template_people.py still FOLDER [scene ...]
    python scripts/make_template_people.py move  FOLDER [scene ...]

It has its own Python (torch, diffusers, transformers, gguf, safetensors, pillow), not CLIPFORGE's. FOLDER holds:
    models/realvis.safetensors   SG161222/RealVisXL_V5.0_Lightning: RealVisXL_V5.0_Lightning_fp16.safetensors
    models/wan5b.gguf            hum-ma/Wan2.2-TI2V-5B-Turbo-GGUF: Wan2_2-TI2V-5B-Turbo-Q8_0.gguf
    models/taew2_2.safetensors   lightx2v/Autoencoders
    wan/                         Wan-AI/Wan2.2-TI2V-5B-Diffusers: text_encoder/, tokenizer/, transformer/config.json
    taehv.py                     github.com/madebyollin/taehv
"""
from __future__ import annotations

import gc
import hashlib
import gc
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

PEOPLE = json.loads((Path(__file__).parent / "template_people.json").read_text())
WIDTH, HEIGHT, FRAMES, STEPS, SHIFT = 1088, 640, 49, 4, 5.0


def wall_above(picture: Image.Image, down: int, beside: float, left: float, right: float, crop: list[int]) -> Image.Image:
    """The person lower in the picture, for words behind the head: the plain wall goes on ``down`` pixels further up. Above the head
    (``left`` to ``right``, shares of the width) it is copied from ``beside`` the person. ``crop``: x, y, width, height."""
    a = np.asarray(picture.convert("RGB")).astype(np.float32)
    height, width, _ = a.shape

    def soft(x: np.ndarray, sigma: float) -> np.ndarray:
        far = int(3 * sigma)
        bell = torch.exp(-torch.arange(-far, far + 1).float() ** 2 / (2 * sigma ** 2))
        t = torch.from_numpy(x.copy()).permute(2, 0, 1)[:, None]
        for way, pad in ((bell[None, None, None] / bell.sum(), (far, far, 0, 0)), (bell[None, None, :, None] / bell.sum(), (0, 0, far, far))):
            t = torch.nn.functional.conv2d(torch.nn.functional.pad(t, pad, mode="replicate"), way)
        return t[:, 0].permute(1, 2, 0).numpy()

    tone = soft(a[:6].mean(0)[None], 40)
    top = a[:down][::-1].copy()
    clean = np.roll(top, int(beside * width), axis=1)
    top, clean = (x - soft(x, 35) + tone for x in (top, clean))
    x = np.arange(width) / width
    mix = np.clip(np.minimum((x - left) / 0.04, (right - x) / 0.04), 0, 1)[None, :, None]
    whole = np.concatenate([top * (1 - mix) + clean * mix, a[:height - down]])
    x0, y0, w, h = crop
    return Image.fromarray(np.clip(whole, 0, 255).astype(np.uint8)).crop((x0, y0, x0 + w, y0 + h)).resize((width, height), Image.LANCZOS)


def still(folder: Path, names: list[str]) -> None:
    from diffusers import DPMSolverMultistepScheduler, StableDiffusionXLPipeline

    pipe = StableDiffusionXLPipeline.from_single_file(str(folder / "models/realvis.safetensors"), torch_dtype=torch.bfloat16)
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config, use_karras_sigmas=True, timestep_spacing="trailing")
    pipe.unet.to(memory_format=torch.channels_last)
    pipe.vae.to(torch.float32)
    (folder / "still").mkdir(exist_ok=True)
    drawn = {}
    for name in names:
        scene = PEOPLE["scenes"][name]
        drawn[name] = pipe(prompt=f"{scene['look']}, {PEOPLE['still_end']}", negative_prompt=PEOPLE["never"], width=1280, height=736, num_inference_steps=6,
                       guidance_scale=1.5, generator=torch.Generator().manual_seed(scene["seed"]), output_type="latent").images
        print(name, "drawn", flush=True)
    vae, processor = pipe.vae, pipe.image_processor
    del pipe  # both together need more than 16 GB
    gc.collect()
    for name, latents in drawn.items():
        with torch.no_grad():
            picture = vae.decode(latents.float() / vae.config.scaling_factor).sample
        done = processor.postprocess(picture)[0]
        if "wall" in PEOPLE["scenes"][name]:
            done = wall_above(done, **PEOPLE["scenes"][name]["wall"])
        done.save(folder / f"still/{name}.png")
        print(name, "still", flush=True)


def _texts(folder: Path, names: list[str]) -> dict[str, Path]:
    """What each scene does, read by the text model once and kept (it does not fit into memory next to the video model)."""
    says = {n: f"{PEOPLE['scenes'][n]['move']}, {PEOPLE['move_end']}" for n in names}
    files = {n: folder / "emb" / f"{hashlib.md5(t.encode()).hexdigest()}.pt" for n, t in says.items()}
    (folder / "emb").mkdir(exist_ok=True)
    if missing := [n for n in names if not files[n].exists()]:
        from transformers import AutoTokenizer, UMT5EncoderModel

        tokenizer = AutoTokenizer.from_pretrained(folder / "wan/tokenizer")
        model = UMT5EncoderModel.from_pretrained(folder / "wan/text_encoder", dtype=torch.bfloat16)
        for n in missing:
            t = tokenizer(says[n], return_tensors="pt", padding="max_length", max_length=512, truncation=True)
            out = model(t.input_ids, t.attention_mask).last_hidden_state
            out[:, int(t.attention_mask.sum()):] = 0
            torch.save(out.clone(), files[n])
        del model
        gc.collect()
    return files


def _video_model(folder: Path):
    from diffusers import WanTransformer3DModel
    from diffusers.loaders.single_file_utils import convert_wan_transformer_to_diffusers
    from safetensors.torch import load_file, save_file

    ready = folder / "wan/turbo_bf16.safetensors"
    if not ready.exists():
        import gguf

        weights = {t.name: torch.from_numpy(np.array(gguf.quants.dequantize(t.data, t.tensor_type))).reshape([int(x) for x in reversed(t.shape)]).to(torch.bfloat16)
                   for t in gguf.GGUFReader(str(folder / "models/wan5b.gguf")).tensors}
        save_file({k: v.contiguous() for k, v in convert_wan_transformer_to_diffusers(weights).items()}, str(ready))
        del weights
        gc.collect()
    config = {k: v for k, v in json.loads((folder / "wan/transformer/config.json").read_text()).items() if not k.startswith("_")}
    with torch.device("meta"):
        model = WanTransformer3DModel(**config)
    model.load_state_dict(load_file(str(ready)), assign=True)
    model.rope = type(model.rope)(config["attention_head_dim"], tuple(config["patch_size"]), config["rope_max_seq_len"])
    return model.eval()


def move(folder: Path, names: list[str]) -> None:
    texts, model = _texts(folder, names), _video_model(folder)
    sys.path.insert(0, str(folder))
    from taehv import TAEHV

    vae = TAEHV(str(folder / "models/taew2_2.safetensors")).float().eval()
    (folder / "vid").mkdir(exist_ok=True)
    frames, rows, columns = (FRAMES - 1) // 4 + 1, HEIGHT // 16, WIDTH // 16
    sigma = torch.linspace(1, 0, STEPS + 1)
    sigma = SHIFT * sigma / (1 + (SHIFT - 1) * sigma)
    moving = torch.ones(frames, rows // 2, columns // 2)
    moving[0] = 0                                          # the first picture is the still and stays
    for name in names:
        image = Image.open(folder / f"still/{name}.png").convert("RGB")
        grow = max(WIDTH / image.width, HEIGHT / image.height)
        image = image.resize((round(image.width * grow), round(image.height * grow)), Image.LANCZOS)
        left, top = (image.width - WIDTH) // 2, (image.height - HEIGHT) // 2
        pixels = torch.from_numpy(np.array(image.crop((left, top, left + WIDTH, top + HEIGHT)))).permute(2, 0, 1).float() / 255
        first = vae.encode_video(pixels[None, None].repeat(1, 4, 1, 1, 1), show_progress_bar=False).permute(0, 2, 1, 3, 4)[:, :, :1]
        x = torch.randn(1, 48, frames, rows, columns, generator=torch.Generator().manual_seed(PEOPLE["scenes"][name]["seed"]))
        x[:, :, :1] = first
        text = torch.load(texts[name])
        for i in range(STEPS):
            speed = model(hidden_states=x.to(torch.bfloat16), timestep=(moving.flatten() * sigma[i] * 1000)[None], encoder_hidden_states=text, return_dict=False)[0].float()
            x = x + (sigma[i + 1] - sigma[i]) * speed
            x[:, :, :1] = first
        out = (vae.decode_video(x.permute(0, 2, 1, 3, 4), parallel=False, show_progress_bar=False)[0].clamp(0, 1) * 255).round().byte().permute(0, 2, 3, 1).numpy()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{out.shape[2]}x{out.shape[1]}", "-r", "24", "-i", "-",
                        "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", str(folder / f"vid/{name}.mp4")], input=out.tobytes(), check=True)
        print(name, "moves", flush=True)


if __name__ == "__main__":
    with torch.inference_mode():
        {"still": still, "move": move}[sys.argv[1]](Path(sys.argv[2]).resolve(), sys.argv[3:] or [n for n, s in PEOPLE["scenes"].items() if "look" in s])
