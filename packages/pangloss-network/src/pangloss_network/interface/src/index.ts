import { defineModule } from "@pangloss/interface-core";

// The interface of network graphs: in the console of the page of an item whose class has a view
// (`_network_meta`, told as `extras.network`), a link "Network"; and the page it leads to, the item's ego network
// drawn with Sigma.js, with the same graph as a list. What a selected edge says of itself is drawn by the module
// that owns the edges, in the place `networkEdge` (`pangloss_derived`: why a derived edge is there).
// (implementation_docs/network.md, "The interface")
export default defineModule({
  name: "pangloss_network",
  requires: [],
  // (the place it draws, which other modules fill: what is said of an edge of the network page)
  places: ["networkEdge"],
  components: {
    NetworkPage: () => import("./components/NetworkPage"),
  },
  routes: [{ path: "/network/:type/:id", component: "NetworkPage" }],
  consoleActions: {
    Network: () => import("./components/NetworkLink"),
  },
});
