import type React from "react";

/** Zonele rezervate 9:16 exacte (union TikTok + Instagram Reels din profiles/zones/safe-zones.json):
 *  sus 14 %, jos 35 %, stânga 11,1 %, dreapta 11,1 %, coloana TikTok dreapta 27,8 % de la 43,75 % jos. */
const ZONE_HATCH: React.CSSProperties = {
  backgroundImage:
    "repeating-linear-gradient(-45deg, rgba(242,210,75,0.08) 0 4px, transparent 4px 10px)",
};

export function SafeZones({ testId = "safe-zones" }: { testId?: string }) {
  return (
    <div data-overlay data-testid={testId} className="pointer-events-none absolute inset-0">
      {/* Sus: 14% */}
      <div
        data-zone="top"
        style={{ height: "14%", ...ZONE_HATCH }}
        className="absolute inset-x-0 top-0 bg-accent/[0.04]"
      />
      {/* Jos: 35% */}
      <div
        data-zone="bottom"
        style={{ height: "35%", ...ZONE_HATCH }}
        className="absolute inset-x-0 bottom-0 bg-accent/[0.04]"
      />
      {/* Stânga: 11,1% (între sus și jos) */}
      <div
        data-zone="left"
        style={{ top: "14%", bottom: "35%", width: "11.1%", ...ZONE_HATCH }}
        className="absolute left-0 bg-accent/[0.04]"
      />
      {/* Dreapta sus: 11,1% (de la 14% la 43,75%) */}
      <div
        data-zone="right"
        style={{ top: "14%", height: "29.75%", width: "11.1%", ...ZONE_HATCH }}
        className="absolute right-0 bg-accent/[0.04]"
      />
      {/* Coloana de butoane TikTok din dreapta: 27,8% lățime, de la 43,75% până la marginea de jos (35%) */}
      <div
        data-zone="right-column"
        style={{ top: "43.75%", bottom: "35%", width: "27.8%", ...ZONE_HATCH }}
        className="absolute right-0 bg-accent/[0.06]"
      />
      {/* Un singur contur curat în L pe perimetrul exact al ariei sigure */}
      <svg
        aria-hidden="true"
        viewBox="0 0 100 100"
        preserveAspectRatio="none"
        className="absolute inset-0 size-full"
      >
        <polygon
          points="11.1,14 88.9,14 88.9,43.75 72.2,43.75 72.2,65 11.1,65"
          fill="none"
          stroke="rgba(242,210,75,0.72)"
          strokeWidth="1.25"
          strokeDasharray="4 3"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
    </div>
  );
}
