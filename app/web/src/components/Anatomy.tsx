// The anatomy editor of the vocal tract workspace: the 13 anatomy parameters of
// VTL's GUI (AnatomyParams), read from the speaker by VTL on the server. Moving
// one moves the speaker's anatomy by the difference VTL's setFor gives
// (app_core/anatomy.py); the shapes keep their values.

import { useLatest } from "../compute";
import type { T } from "../i18n";
import { useClient } from "../store";
import { useWorkspace } from "../workspace";
import { ValueRow } from "./Params";

interface AnatomyParams {
  names: string[]; values: number[]; min: number[]; max: number[];
  groups: [string, string[]][];
  /** the values as last saved, when the anatomy has edits */
  saved: number[] | null;
}

export function useAnatomyParams(speaker: string | null) {
  const c = useClient();
  const rev = speaker ? c.anatomyRev.get(speaker) ?? 0 : 0;
  return useLatest<AnatomyParams>("anatomy_params", speaker ? { speaker, rev } : null);
}

const UNIT: Record<string, string> = { A0: "°" };

export function AnatomyInfo() {
  const w = useWorkspace();
  return w.speaker ? <span className="mono clip" title={w.speaker}>{w.speaker}</span> : null;
}

export function AnatomyEditor({ t }: { t: T }) {
  const w = useWorkspace();
  const a = useAnatomyParams(w.speaker);
  if (!w.speaker || !a) return <div className="abody empty">{t("loading")}</div>;
  const at = (n: string) => a.names.indexOf(n);
  return (
    <div className="params">
      {a.groups.map(([g, names]) => (
        <div className="group" key={g}>
          <h3>{t("anat.group." + g)}</h3>
          {names.filter((n) => at(n) >= 0).map((n) => {
            const i = at(n);
            const edited = !!a.saved && Math.abs(a.saved[i] - a.values[i]) > 5e-4;
            return (
              <ValueRow key={n} wide label={`${n} ${t("anat." + n)}`}
                title={`${n} · ${t("anat." + n)} [${UNIT[n] ?? "cm"}]` + (edited ? ` · ${t("anat.saved")} ${a.saved![i].toFixed(3)}` : "")}
                min={a.min[i]} max={a.max[i]} value={a.values[i]} edited={edited}
                op="anatomy.set_params" args={{ speaker: w.speaker, param: n }} />
            );
          })}
        </div>
      ))}
      <p className="hint">{t("anat.note")}</p>
    </div>
  );
}
