/** The workspaces in two layers (README: 二つの層).
 *  - "speaker": one speaker, several scores, everything linked (the speaker's anatomy,
 *    glottis, scores and sentences);
 *  - "work": several speakers side by side (compare; later the chorus): the design's
 *    "work" stage.
 *  The tabs and the editor menu both follow this order. */
export const LAYERS: { id: "speaker" | "work"; workspaces: string[] }[] = [
  { id: "speaker", workspaces: ["tract", "glottis", "articulation", "speak", "sing"] },
  { id: "work", workspaces: ["compare"] },
];
export const WORKSPACES = LAYERS.flatMap((l) => l.workspaces);
export const layerOf = (ws: string) => LAYERS.find((l) => l.workspaces.includes(ws))?.id ?? "speaker";
