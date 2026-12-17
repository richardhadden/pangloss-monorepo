// Reads the manifests of interface modules (TypeScript, with lazy imports) and
// prints them as JSON, one per file given, on the last line: `pangloss interface check` uses it.
// Vite's loader compiles them as the application would. Run in interface-app. Each is also checked against the shape
// interface-core says a manifest has (`checkManifest`, `MODULE_SHAPE`), and every part it gives is loaded, as the
// application's server would load it (`checkSlots` for those given to named places, `checkParts` for the rest): what
// does not fit (a part that cannot be imported or does not compile) is in its `shapeProblems`, and what may be right
// (a part given to a place no module given draws, a part that throws as it runs outside the application) in its
// `shapeWarnings`. Then each file of a module that was loaded is looked at for a name it imports that the file it
// imports from does not export (`missingNames`): Vite's loader gives such a name as `undefined` and goes on; and for a
// place it reads by name (`useModules().slot("admin")`) that it does not declare in its `places` (`placesRead`).
import { realpathSync } from "node:fs";
import { dirname, relative, sep } from "node:path";
import solid from "@solidjs/vite-plugin";
import { createServer } from "vite";

// (how Vite's loader writes a static import in what it has compiled: the address, and the names imported)
const IMPORT = /__vite_ssr_import__\("([^"]+)", \{"importedNames":(\[[^\]]*\])\}\)/g;

// (the file as the modules' roots are named; what is no file on the disk, a virtual module, is none)
function real(file) {
  try {
    return file && realpathSync(file);
  } catch {
    return undefined;
  }
}

/** For each root of a module (its directory), the names its files import from a file loaded here that does not export
 *  them: `[root, {path: [file], problem}]`. A file that failed as it ran is not asked (its exports may be half made);
 *  nor is what is not loaded by Vite's loader (a package left to Node) */
function missingNames(environment, roots) {
  const found = [];
  const graph = environment.moduleGraph;
  for (const node of graph.idToModuleMap.values()) {
    const file = real(node.file);
    const root = file && roots.find((each) => file.startsWith(each + sep));
    const code = node.transformResult?.code;
    if (!root || !code) continue;
    for (const [, url, names] of code.matchAll(IMPORT)) {
      const target = graph.urlToModuleMap.get(url);
      const exports = target?.ssrModule;
      if (!exports || target.ssrError) continue;
      for (const name of JSON.parse(names)) {
        if (name in exports) continue;
        const from = real(target.file) ? relative(dirname(file), real(target.file)) : url;
        found.push([
          root,
          {
            path: [relative(root, file)],
            problem: `imports ${JSON.stringify(name)} from ${JSON.stringify(from.startsWith(".") ? from : `./${from}`)}, which does not export it`,
          },
        ]);
      }
    }
  }
  return found;
}

// (a place read by a name written out, `.slot("admin")`, as it is in what Vite's loader has compiled; a name worked out
// as the code runs is not seen)
const SLOT_READ = /\.slot\(\s*(["'`])([A-Za-z_$][\w$]*)\1\s*\)/g;

/** For each root of a module, the places its loaded files read by name that it does not declare (`places`): a problem
 *  when no module given and not core declares it either (nothing draws there but this module, which has not said so),
 *  a warning when another module declares it (a place is declared by the module that draws it) */
function placesRead(environment, roots, manifests, corePlaces) {
  const found = [];
  const declaredBy = new Map();
  for (const [index, manifest] of manifests.entries()) {
    for (const place of Array.isArray(manifest?.places) ? manifest.places : []) {
      if (!declaredBy.has(place)) declaredBy.set(place, index);
    }
  }
  for (const node of environment.moduleGraph.idToModuleMap.values()) {
    const file = real(node.file);
    const index = file ? roots.findIndex((each) => file.startsWith(each + sep)) : -1;
    const code = node.transformResult?.code;
    if (index < 0 || !code) continue;
    const own = Array.isArray(manifests[index]?.places) ? manifests[index].places : [];
    const seen = new Set();
    for (const [, , place] of code.matchAll(SLOT_READ)) {
      if (own.includes(place) || corePlaces.includes(place) || seen.has(place)) continue;
      seen.add(place);
      const other = declaredBy.get(place);
      const path = [relative(roots[index], file)];
      found.push([
        index,
        other === undefined
          ? { path, problem: `reads the place ${JSON.stringify(place)}, which its manifest does not declare: add it to \`places\`` }
          : {
              path,
              problem: `reads the place ${JSON.stringify(place)}, which ${manifests[other]?.name ?? "another module"} declares: a place is declared by the module that draws it`,
              warning: true,
            },
      ]);
    }
  }
  return found;
}

const server = await createServer({
  configFile: false,
  // (the library is source, with JSX: compiled as the application compiles it)
  plugins: [solid({ ssr: true, extensions: [".jsx", ".tsx"] })],
  ssr: { noExternal: ["@pangloss/interface-core"] },
  logLevel: "silent",
  appType: "custom",
  server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
try {
  const { checkManifest, checkParts, checkSlots, placesOf, CORE_PLACES } = await server.ssrLoadModule("@pangloss/interface-core/schema");
  const loaded = [];
  for (const file of process.argv.slice(2)) loaded.push((await server.ssrLoadModule(file)).default);
  // (the places every module given declares: a part is checked against all of them, not only its own module's)
  const places = placesOf(loaded);
  const foundBy = [];
  for (const manifest of loaded) {
    foundBy.push([...checkManifest(manifest), ...(await checkSlots(manifest, places)), ...(await checkParts(manifest))]);
  }
  // (each module's directory, `modules/<app>`, as the files are named in the loader's graph)
  const roots = process.argv.slice(2).map((file) => dirname(dirname(realpathSync(file))));
  for (const [root, problem] of missingNames(server.environments.ssr, roots)) foundBy[roots.indexOf(root)].push(problem);
  for (const [index, problem] of placesRead(server.environments.ssr, roots, loaded, CORE_PLACES)) foundBy[index].push(problem);
  const manifests = [];
  for (const [index, manifest] of loaded.entries()) {
    const found = foundBy[index];
    const shapeProblems = found.filter((each) => !each.warning);
    const shapeWarnings = found.filter((each) => each.warning).map(({ path, problem }) => ({ path, problem }));
    if (typeof manifest !== "object" || manifest === null) {
      manifests.push({ name: "", shapeProblems, shapeWarnings });
      continue;
    }
    manifests.push({
      shapeProblems,
      shapeWarnings,
      places: Array.isArray(manifest.places) ? manifest.places : [],
      name: manifest.name,
      requires: Array.isArray(manifest.requires) ? manifest.requires : [],
      components: Object.keys(manifest.components ?? {}),
      collapseRules: Object.keys(manifest.collapseRules ?? {}),
      consoleActions: Object.keys(manifest.consoleActions ?? {}),
      newItemActions: Object.keys(manifest.newItemActions ?? {}),
      newItemFields: Object.keys(manifest.newItemFields ?? {}),
      editItemFields: Object.keys(manifest.editItemFields ?? {}),
      itemSections: Object.keys(manifest.itemSections ?? {}),
      itemNotices: Object.keys(manifest.itemNotices ?? {}),
      slots: Object.fromEntries(Object.entries(manifest.slots ?? {}).map(([slot, parts]) => [slot, Object.keys(parts ?? {})])),
      incomingViews: Object.keys(manifest.incomingViews ?? {}),
      resultMarks: Object.keys(manifest.resultMarks ?? {}),
      partActions: Object.keys(manifest.partActions ?? {}),
      listLabels: Object.keys(manifest.listLabels ?? {}),
      listFilters: Object.keys(manifest.listFilters ?? {}),
      labelFormatters: Object.keys(manifest.labelFormatters ?? {}),
      routes: (Array.isArray(manifest.routes) ? manifest.routes : []).map((route) => ({ path: route?.path, component: route?.component })),
    });
  }
  console.log(JSON.stringify(manifests));
} finally {
  await server.close();
}
