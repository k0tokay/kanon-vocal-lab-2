/** The workspaces in two layers (README: 二つの層).
 *  - "speaker": one speaker, several scores, everything linked (the speaker's anatomy,
 *    glottis, scores and sentences);
 *  - "work": several speakers side by side (compare; later the chorus): the design's
 *    "work" stage.
 *  The tabs and the editor menu both follow this order.
 *
 *  Names (2026-11-29): "tract" is the speaker's anatomy (new), "articulation" the tract
 *  shapes (was "tract"), "gesture" the gestural score (was "articulation"). */
export const LAYERS: { id: "speaker" | "work"; workspaces: string[] }[] = [
  { id: "speaker", workspaces: ["tract", "glottis", "articulation", "gesture", "speak", "sing", "estimate"] },
  { id: "work", workspaces: ["compare"] },
];
export const WORKSPACES = LAYERS.flatMap((l) => l.workspaces);
export const layerOf = (ws: string) => LAYERS.find((l) => l.workspaces.includes(ws))?.id ?? "speaker";

/** The workspace an old name meant (before the names of 2026-11-29). */
export const OLD_NAMES: Record<string, string> = { tract: "articulation", articulation: "gesture" };
/** The workspace shown when none is named. */
export const DEFAULT_WS = "articulation";
