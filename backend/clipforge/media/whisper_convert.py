"""Turn a Hugging Face Whisper checkpoint into a CTranslate2 model that faster-whisper can run.

Some speech models are published only as Transformers weights (``model.safetensors``), with no
faster-whisper build. CTranslate2's own converter needs PyTorch and Transformers, which CLIPFORGE
does not install (more than 2 GB). This module does the same conversion with numpy alone: it reads the
safetensors file (a JSON header and raw arrays, no code inside), maps each weight to CTranslate2's
Whisper layout exactly as ``ctranslate2.converters.transformers.WhisperLoader`` does, and saves the
model in float16 (as the faster-whisper models published by Systran are), so it is quantised at load
time like any other model (int8 on the processor).

The result is checked against the published faster-whisper build of the same model in
``tests/test_whisper_convert.py`` (whisper-tiny): the same words for the same audio.
"""

from __future__ import annotations

import json
import shutil
import struct
from pathlib import Path

import numpy as np

_DTYPES = {"F32": np.float32, "F16": np.float16, "F64": np.float64, "I64": np.int64, "I32": np.int32,
           "I16": np.int16, "I8": np.int8, "U8": np.uint8, "BOOL": np.bool_}
#: A safetensors header larger than this is not a model file.
_MAX_HEADER = 100 << 20


class ConversionError(RuntimeError):
    pass


def read_safetensors(path: Path) -> dict[str, np.ndarray]:
    """The arrays of a safetensors file, memory-mapped (read from disk only when used)."""
    size = path.stat().st_size
    with path.open("rb") as handle:
        prefix = handle.read(8)
        if len(prefix) != 8:
            raise ConversionError(f"{path.name} is not a safetensors file")
        length = struct.unpack("<Q", prefix)[0]
        if not 2 <= length <= min(_MAX_HEADER, size - 8):
            raise ConversionError(f"{path.name} has a broken header")
        try:
            header = json.loads(handle.read(length))
        except ValueError as exc:
            raise ConversionError(f"{path.name} has a broken header") from exc
    if not isinstance(header, dict):
        raise ConversionError(f"{path.name} has a broken header")
    base = 8 + length
    data = np.memmap(path, dtype=np.uint8, mode="r")
    out: dict[str, np.ndarray] = {}
    for name, info in header.items():
        if name == "__metadata__":
            continue
        try:
            dtype, shape, (first, last) = info["dtype"], [int(n) for n in info["shape"]], info["data_offsets"]
        except (KeyError, TypeError, ValueError) as exc:
            raise ConversionError(f"{path.name}: weight {name!r} is described wrongly") from exc
        if not 0 <= first <= last <= size - base:
            raise ConversionError(f"{path.name}: weight {name!r} lies outside the file")
        raw = data[base + first:base + last]
        if dtype == "BF16":  # numpy has no bfloat16: its bits are the top half of a float32
            array = (raw.view(np.uint16).astype(np.uint32) << 16).view(np.float32)
        elif dtype in _DTYPES:
            array = raw.view(_DTYPES[dtype])
        else:
            raise ConversionError(f"{path.name}: weight {name!r} has the unsupported type {dtype}")
        if array.size != int(np.prod(shape, dtype=np.int64)):
            raise ConversionError(f"{path.name}: weight {name!r} has the wrong size")
        out[name] = array.reshape(shape)
    return out


def vocabulary(tokenizer: dict, vocab_size: int) -> list[str]:
    """Token strings by id (the tokenizer's vocabulary and its added tokens), cut or filled with
    Whisper's timestamp tokens to the model's vocabulary size, as CTranslate2's converter makes it."""
    by_id: dict[int, str] = {}
    for token, index in (tokenizer.get("model") or {}).get("vocab", {}).items():
        by_id[int(index)] = token
    for added in tokenizer.get("added_tokens") or []:
        by_id[int(added["id"])] = added["content"]
    if not by_id:
        raise ConversionError("tokenizer.json has no vocabulary")
    count = max(by_id) + 1
    if len(by_id) != count:
        raise ConversionError("tokenizer.json has gaps in its vocabulary")
    tokens = [by_id[i] for i in range(count)][:vocab_size]
    tokens.extend("<|%.2f|>" % (i * 0.02) for i in range(vocab_size - len(tokens)))
    return tokens


def convert(source: Path, output: Path, *, quantization: str = "float16") -> Path:
    """Convert the Whisper checkpoint in ``source`` (config.json, generation_config.json,
    tokenizer.json, a processor or preprocessor config and model.safetensors) into ``output``."""
    from ctranslate2.converters import utils
    from ctranslate2.specs import common_spec, whisper_spec

    config = json.loads((source / "config.json").read_text(encoding="utf-8"))
    generation_path = source / "generation_config.json"
    generation = json.loads(generation_path.read_text(encoding="utf-8")) if generation_path.is_file() else {}
    tokenizer = json.loads((source / "tokenizer.json").read_text(encoding="utf-8"))
    if "WhisperForConditionalGeneration" not in (config.get("architectures") or []):
        raise ConversionError("This is not a Whisper speech model")
    weights = read_safetensors(source / "model.safetensors")

    def get(name: str) -> np.ndarray:
        if name not in weights:
            raise ConversionError(f"model.safetensors has no weight {name!r}")
        return weights[name]

    def linear(spec, prefix: str) -> None:
        spec.weight = get(prefix + "weight")
        if prefix + "bias" in weights:
            spec.bias = weights[prefix + "bias"]

    def layer_norm(spec, prefix: str) -> None:
        spec.gamma, spec.beta = get(prefix + "weight"), get(prefix + "bias")

    def attention(spec, prefix: str, *, self_attention: bool) -> None:
        split = [common_spec.LinearSpec() for _ in range(3)]
        for part, name in zip(split, ("q_proj", "k_proj", "v_proj"), strict=True):
            linear(part, f"{prefix}{name}.")
        if self_attention:
            utils.fuse_linear(spec.linear[0], split)
        else:
            utils.fuse_linear(spec.linear[0], split[:1])
            utils.fuse_linear(spec.linear[1], split[1:])
        linear(spec.linear[-1], f"{prefix}out_proj.")

    spec = whisper_spec.WhisperSpec(config["encoder_layers"], config["encoder_attention_heads"],
                                    config["decoder_layers"], config["decoder_attention_heads"])
    enc = "model.encoder."
    linear(spec.encoder.conv1, enc + "conv1.")
    linear(spec.encoder.conv2, enc + "conv2.")
    spec.encoder.position_encodings.encodings = get(enc + "embed_positions.weight")
    layer_norm(spec.encoder.layer_norm, enc + "layer_norm.")
    for n, layer in enumerate(spec.encoder.layer):
        p = f"{enc}layers.{n}."
        attention(layer.self_attention, p + "self_attn.", self_attention=True)
        layer_norm(layer.self_attention.layer_norm, p + "self_attn_layer_norm.")
        linear(layer.ffn.linear_0, p + "fc1.")
        linear(layer.ffn.linear_1, p + "fc2.")
        layer_norm(layer.ffn.layer_norm, p + "final_layer_norm.")
    dec = "model.decoder."
    spec.decoder.embeddings.weight = get(dec + "embed_tokens.weight")
    spec.decoder.position_encodings.encodings = get(dec + "embed_positions.weight")
    layer_norm(spec.decoder.layer_norm, dec + "layer_norm.")
    for n, layer in enumerate(spec.decoder.layer):
        p = f"{dec}layers.{n}."
        attention(layer.self_attention, p + "self_attn.", self_attention=True)
        layer_norm(layer.self_attention.layer_norm, p + "self_attn_layer_norm.")
        attention(layer.attention, p + "encoder_attn.", self_attention=False)
        layer_norm(layer.attention.layer_norm, p + "encoder_attn_layer_norm.")
        linear(layer.ffn.linear_0, p + "fc1.")
        linear(layer.ffn.linear_1, p + "fc2.")
        layer_norm(layer.ffn.layer_norm, p + "final_layer_norm.")
    # The output projection is tied to the token embeddings unless the checkpoint has its own.
    spec.decoder.projection.weight = weights.get("proj_out.weight", spec.decoder.embeddings.weight)

    cfg = spec.config
    cfg.suppress_ids = generation.get("suppress_tokens", config.get("suppress_tokens"))
    cfg.suppress_ids_begin = generation.get("begin_suppress_tokens", config.get("begin_suppress_tokens"))
    lang_to_id = generation.get("lang_to_id") or {}
    cfg.lang_ids = sorted(int(v) for v in lang_to_id.values())
    heads = generation.get("alignment_heads")
    if not heads:  # CTranslate2's default: every head of the last half of the decoder layers
        layers, count = config["decoder_layers"], config["decoder_attention_heads"]
        heads = [[a, b] for a in range(layers // 2, layers) for b in range(count)]
    cfg.alignment_heads = [tuple(int(x) for x in h) for h in heads]
    spec.register_vocabulary(vocabulary(tokenizer, int(config["vocab_size"])))
    spec.validate()
    spec.optimize(quantization=quantization)

    staging = output.with_name(output.name + ".partial")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    spec.save(str(staging))
    shutil.copyfile(source / "tokenizer.json", staging / "tokenizer.json")
    (staging / "preprocessor_config.json").write_text(json.dumps(feature_config(source, config), indent=2),
                                                      encoding="utf-8")
    if output.exists():
        shutil.rmtree(output)
    staging.replace(output)
    return output


def feature_config(source: Path, config: dict) -> dict:
    """faster-whisper reads the audio features' settings from a flat ``preprocessor_config.json``;
    newer checkpoints keep them under ``feature_extractor`` in ``processor_config.json``."""
    for name in ("preprocessor_config.json", "processor_config.json"):
        path = source / name
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            data = data.get("feature_extractor", data) if isinstance(data, dict) else {}
            if isinstance(data, dict) and data.get("feature_size"):
                return data
    return {"feature_size": int(config.get("num_mel_bins", 80)), "sampling_rate": 16000, "hop_length": 160,
            "chunk_length": 30, "n_fft": 400}
