import { useCallback, useEffect, useRef, useState } from "react";
import { Folder, Plus } from "lucide-react";
import { Button } from "../primitives/button.jsx";
import { Input } from "../primitives/input.jsx";
import { useI18n } from "../i18n/index.js";
import { ageLabel, lastActivity } from "../lib/age.js";

const messageOf = (failure) => failure instanceof Error ? failure.message : String(failure);

// The preview over a project's card: the thumbnail of its most recent model, as a Recent card
// shows it (loaded through the same `loadThumbnail` the home passes its cards), with a folder
// icon centred on top. With no pictured model the preview area still stands, on the same
// neutral background, with the folder icon alone — never a broken image.
function ProjectPreview({ model, loadThumbnail }) {
  const [image, setImage] = useState(null);
  useEffect(() => {
    let active = true;
    if (!model?.thumbnail || model.missing || !loadThumbnail) { setImage(null); return; }
    void loadThumbnail(model).then(value => { if (active) setImage(value); }).catch(() => {});
    return () => { active = false; };
  }, [model, loadThumbnail]);
  return <span className="cad-library-thumbnail">
    {image ? <img src={image} alt="" /> : null}
    <span className="cad-library-folder-overlay"><Folder aria-hidden="true" /></span>
  </span>;
}

// The most recent of a project's models in the home's library (by path or document id),
// or null where none of its files are listed (or pictured) yet.
function latestModel(project, models) {
  const files = new Set(project.files ?? []);
  return models
    .filter(model => files.has(model.path) || (model.id && files.has(model.id)))
    .sort((a, b) => (lastActivity(b) ?? -1) - (lastActivity(a) ?? -1))[0] ?? null;
}

/** The home's Projects section, below Recent: a heading row with the project count
 *  and an icon-only "+" affordance, project cards mirroring Recent's cards (preview
 *  on top, name and muted meta in the footer) in grid mode, or project rows
 *  mirroring Recent's list rows in list mode, and, while creating, a name input +
 *  Create project form. Absent when the host hands no studio source.
 * @param {{ source: import("./types.js").StudioSource, onOpenProject?: (project: import("./types.js").StudioProject) => void, models?: readonly import("../library/ModelLibrary.js").LibraryModel[], loadThumbnail?: (model: import("../library/ModelLibrary.js").LibraryModel) => Promise<string | null>, layout?: import("../tab-store/tabRecord.js").LibraryLayout }} props
 */
export function ProjectsSection({ source, onOpenProject, models = [], loadThumbnail, layout = "grid" }) {
  const { t, locale } = useI18n();
  const [projects, setProjects] = useState([]);
  const [counts, setCounts] = useState({});
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const current = useRef(source);
  current.current = source;

  const refresh = useCallback(async () => {
    const list = await current.current.listProjects();
    setProjects(list);
    const entries = await Promise.all(list.map(async project => {
      try { return [project.id, (await current.current.listChats(project.id)).length]; }
      catch { return [project.id, 0]; }
    }));
    setCounts(Object.fromEntries(entries));
    return list;
  }, []);

  useEffect(() => { refresh().catch(failure => setError(messageOf(failure))); }, [refresh]);

  const create = async () => {
    const trimmed = name.trim();
    if (!trimmed) return;
    setError("");
    try {
      const created = await current.current.createProject(trimmed);
      setName(""); setCreating(false);
      await refresh();
      onOpenProject?.(created);
    } catch (failure) { setError(messageOf(failure)); }
  };

  const status = project => {
    const count = counts[project.id];
    return [count === undefined ? null : t("studio.chatCount", { count }), project.updated ? ageLabel(project.updated, Date.now(), t, locale) : null]
      .filter(Boolean).join(" · ");
  };

  return <section aria-label={t("studio.projects")} data-studio-projects="" className="mt-10">
    <div className="mb-4 flex items-center gap-2">
      <h2 className="cad-library-heading">{t("studio.projects")}{projects.length ? <span className="cad-library-count">{projects.length}</span> : null}</h2>
      <Button type="button" variant="ghost" size="icon-xs" className="size-control" aria-label={t("studio.newProjectAria")}
        title={t("studio.newProjectAria")} aria-expanded={creating}
        onClick={() => setCreating(previous => !previous)}>
        <Plus className="size-4" aria-hidden="true" />
      </Button>
    </div>
    {creating ? <form className="mb-4 flex max-w-md items-center gap-2" onSubmit={event => { event.preventDefault(); void create(); }}>
      <Input value={name} onChange={event => setName(event.target.value)} autoFocus
        placeholder={t("studio.newProject")} aria-label={t("studio.newProject")} className="h-control min-w-0 flex-1 text-ui" />
      <Button type="submit" variant="default" size="control">{t("studio.createProject")}</Button>
      <Button type="button" variant="ghost" size="control" onClick={() => { setCreating(false); setName(""); setError(""); }}>{t("studio.cancel")}</Button>
    </form> : null}
    {error ? <p role="alert" className="mb-4 text-xs text-destructive">{error}</p> : null}
    {!projects.length && !creating ? <p className="text-muted-foreground">{t("studio.noProjects")}</p> : null}
    {layout === "list" ? <div className="cad-library-table"><ul className="cad-library-list" aria-label={t("studio.projects")}>
      {projects.map(project => <li key={project.id} className="cad-library-row">
        <div className="cad-library-main">
          <button type="button" className="cad-library-open"
            aria-label={t("studio.openProjectAria", { name: project.name })} onClick={() => onOpenProject?.(project)}>
            <span className="cad-library-name">
              <ProjectPreview model={latestModel(project, models)} loadThumbnail={loadThumbnail} />
              <span className="cad-library-label">{project.name}</span>
            </span>
            <span className="cad-library-status">{status(project)}</span>
          </button>
        </div>
      </li>)}
    </ul></div>
    : <ul className="cad-library-grid" aria-label={t("studio.projects")}>
      {projects.map(project => <li key={project.id} className="cad-library-card">
        <button type="button" className="cad-library-open"
          aria-label={t("studio.openProjectAria", { name: project.name })} onClick={() => onOpenProject?.(project)}>
          <ProjectPreview model={latestModel(project, models)} loadThumbnail={loadThumbnail} />
          <span className="cad-library-body">
            <span className="cad-library-text">
              <span className="cad-library-label">{project.name}</span>
              <span className="cad-library-status">{status(project)}</span>
            </span>
          </span>
        </button>
      </li>)}
    </ul>}
  </section>;
}
