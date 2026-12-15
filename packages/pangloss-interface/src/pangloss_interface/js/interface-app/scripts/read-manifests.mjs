// Reads the manifests of interface modules (TypeScript, with lazy imports that are not called) and
// prints them as JSON, one per file given, on the last line: `pangloss interface check` uses it.
// Vite's loader compiles them as the application would. Run in interface-app. Each is also checked against the shape
// interface-core says a manifest has (`checkManifest`, `MODULE_SHAPE`): what does not fit is in its `shapeProblems`.
import solid from "@solidjs/vite-plugin";
import { createServer } from "vite";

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
  const { checkManifest } = await server.ssrLoadModule("@pangloss/interface-core/schema");
  const manifests = [];
  for (const file of process.argv.slice(2)) {
    const { default: manifest } = await server.ssrLoadModule(file);
    const shapeProblems = checkManifest(manifest);
    if (typeof manifest !== "object" || manifest === null) {
      manifests.push({ name: "", shapeProblems });
      continue;
    }
    manifests.push({
      shapeProblems,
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
