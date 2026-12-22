"use client";

import qrcode from "qrcode-generator";
import { useMemo } from "react";

/** A QR code drawn as one SVG path: dark on white in every theme, because cameras need that contrast. */
export function QrCode({ value, label, size = 208 }: { value: string; label: string; size?: number }) {
  const { path, side } = useMemo(() => {
    const code = qrcode(0, "M");
    code.addData(value);
    code.make();
    const count = code.getModuleCount();
    let d = "";
    for (let row = 0; row < count; row++) {
      for (let col = 0; col < count; col++) if (code.isDark(row, col)) d += `M${col + 4} ${row + 4}h1v1h-1z`;
    }
    return { path: d, side: count + 8 }; // four blank modules around it, as the standard asks
  }, [value]);
  return (
    <svg role="img" aria-label={label} viewBox={`0 0 ${side} ${side}`} width={size} height={size} shapeRendering="crispEdges"
      className="shrink-0 rounded-xl" data-qr={value}>
      <rect width={side} height={side} fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  );
}
