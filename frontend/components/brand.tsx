import clsx from "clsx";
import { useId } from "react";

/** Apple-style continuous-corner square (a superellipse), on a 1024 grid. */
const SQUIRCLE = "M1024.0 512.0 L1023.6 684.0 L1022.2 738.8 L1020.0 778.3 L1016.9 810.2 L1013.0 837.2 L1008.0 860.7 L1002.2 881.4 L995.4 900.0 L987.6 916.7 L978.7 931.8 L968.8 945.4 L957.7 957.7 L945.4 968.8 L931.8 978.7 L916.7 987.6 L900.0 995.4 L881.4 1002.2 L860.7 1008.0 L837.2 1013.0 L810.2 1016.9 L778.3 1020.0 L738.8 1022.2 L684.0 1023.6 L512.0 1024.0 L340.0 1023.6 L285.2 1022.2 L245.7 1020.0 L213.8 1016.9 L186.8 1013.0 L163.3 1008.0 L142.6 1002.2 L124.0 995.4 L107.3 987.6 L92.2 978.7 L78.6 968.8 L66.3 957.7 L55.2 945.4 L45.3 931.8 L36.4 916.7 L28.6 900.0 L21.8 881.4 L16.0 860.7 L11.0 837.2 L7.1 810.2 L4.0 778.3 L1.8 738.8 L0.4 684.0 L0.0 512.0 L0.4 340.0 L1.8 285.2 L4.0 245.7 L7.1 213.8 L11.0 186.8 L16.0 163.3 L21.8 142.6 L28.6 124.0 L36.4 107.3 L45.3 92.2 L55.2 78.6 L66.3 66.3 L78.6 55.2 L92.2 45.3 L107.3 36.4 L124.0 28.6 L142.6 21.8 L163.3 16.0 L186.8 11.0 L213.8 7.1 L245.7 4.0 L285.2 1.8 L340.0 0.4 L512.0 0.0 L684.0 0.4 L738.8 1.8 L778.3 4.0 L810.2 7.1 L837.2 11.0 L860.7 16.0 L881.4 21.8 L900.0 28.6 L916.7 36.4 L931.8 45.3 L945.4 55.2 L957.7 66.3 L968.8 78.6 L978.7 92.2 L987.6 107.3 L995.4 124.0 L1002.2 142.6 L1008.0 163.3 L1013.0 186.8 L1016.9 213.8 L1020.0 245.7 L1022.2 285.2 L1023.6 340.0Z";

/** The isometric "C": its left face and the top and bottom faces (a cube opened on one side). */
const C_LEFT = "M840.0 547.0 L557.0 755.7 L557.0 1177.0 L840.0 1385.7 Z";
const C_TOP = "M840.0 547.0 L1066.0 380.3 L1373.0 606.7 L1147.0 773.4 Z";
const C_BOTTOM = "M840.0 1385.7 L1066.0 1552.4 L1373.0 1326.0 L1147.0 1159.3 Z";

/**
 * The CLIPFORGE mark: an isometric "C" on a glass squircle in the brand gradient. The same drawing as app/icon.svg
 * and the Windows icon (docs/brand/clipforge-mark.svg). Size it with a size-* class (default size-9).
 */
export function BrandMark({ className }: { className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <span className={clsx("relative inline-flex shrink-0 drop-shadow-[0_8px_18px_rgba(110,60,230,0.45)]", className ?? "size-9")} aria-hidden>
      <svg viewBox="0 0 1024 1024" className="size-full" focusable="false">
        <defs>
          <linearGradient id={`${id}bg`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#4f46e5" />
            <stop offset="0.5" stopColor="#7c3aed" />
            <stop offset="1" stopColor="#c026d3" />
          </linearGradient>
          <radialGradient id={`${id}glow`} cx="0.28" cy="0.18" r="0.9">
            <stop offset="0" stopColor="#fff" stopOpacity="0.28" />
            <stop offset="0.55" stopColor="#fff" stopOpacity="0" />
          </radialGradient>
          <linearGradient id={`${id}sheen`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#fff" stopOpacity="0.2" />
            <stop offset="0.45" stopColor="#fff" stopOpacity="0.03" />
            <stop offset="0.6" stopColor="#fff" stopOpacity="0" />
            <stop offset="1" stopColor="#000" stopOpacity="0.14" />
          </linearGradient>
          <linearGradient id={`${id}top`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#ffffff" />
            <stop offset="1" stopColor="#ece6ff" />
          </linearGradient>
          <linearGradient id={`${id}bottom`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#ddd3ff" />
            <stop offset="1" stopColor="#f3c6f7" />
          </linearGradient>
        </defs>
        <path d={SQUIRCLE} fill={`url(#${id}bg)`} />
        <path d={SQUIRCLE} fill={`url(#${id}glow)`} />
        <path d={SQUIRCLE} fill={`url(#${id}sheen)`} />
        <path d={SQUIRCLE} fill="none" stroke="#fff" strokeOpacity="0.18" strokeWidth="6" />
        <g transform="translate(512 512) scale(0.4351) translate(-965.5 -966.35)">
          <path d={C_LEFT} fill="#fff" />
          <path d={C_TOP} fill={`url(#${id}top)`} />
          <path d={C_BOTTOM} fill={`url(#${id}bottom)`} />
        </g>
      </svg>
    </span>
  );
}
