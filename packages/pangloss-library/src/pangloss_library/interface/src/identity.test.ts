import type { FieldDefinition, ModelDefinition, ModelDefinitions } from "@pangloss/interface-core";
import { describe, expect, it } from "vitest";
import {
  byContext,
  claimDirect,
  claimHref,
  claimsHeld,
  contested,
  grouped,
  clusterClaimHref,
  disputes,
  further,
  hasCluster,
  identityFields,
  included,
  saidDifferent,
  identityIncoming,
  stepsOf,
  hasMergeWarnings,
  mergeWarnings,
} from "./identity";
import type { Claim, Cluster } from "./identity";

const base = { description: null, dbField: false, readOnly: false, required: false, nullable: true };
const relation = (name: string, options: unknown[], markers?: unknown[]): FieldDefinition =>
  ({ ...base, name, key: name, kind: "relation", many: true, reverseName: `${name}_reverse`, options, validators: [], subclasses: [], markers }) as FieldDefinition;
const model = (name: string, kind: ModelDefinition["kind"], fields: FieldDefinition[], incoming: unknown[] = []): ModelDefinition =>
  ({ name, kind, abstract: false, parent: null, concreteTypes: [name], fields, incoming, interfaceMeta: null }) as unknown as ModelDefinition;

const CLAIM = [{ name: "IdentityClaim", keepOnMerge: true, identityClaim: true }];
const person = { kind: "entity", type: "Person", edgeModel: null };
const sameEntity = { kind: "reifiedRelationDocument", type: "SameEntity", edgeModel: null, params: {} };
const inRole = { kind: "reifiedRelation", type: "InRole", edgeModel: null, params: { T: { typeVar: "T", options: [person] } } };
const negative = {
  kind: "semanticSpace",
  type: "Negative",
  edgeModel: null,
  params: { T: { typeVar: "T", options: [{ kind: "document", type: "Statement", edgeModel: null }, sameEntity] } },
};

const DEFINITIONS = {
  models: {
    Person: model("Person", "Entity", [], [
      { name: "entities_reverse", key: "entitiesReverse", sources: [{ model: "SameAs", field: "entities", viaReified: false }] },
      { name: "statements_reverse", key: "statementsReverse", sources: [{ model: "Factoid", field: "statements", viaReified: true }] },
      // (held by a wrapper that claims nothing, and named plainly by a document: neither is looked through)
      { name: "by_reverse", key: "byReverse", sources: [{ model: "Activity", field: "by", viaReified: true }] },
      { name: "about_reverse", key: "aboutReverse", sources: [{ model: "Activity", field: "about", viaReified: false }] },
      // (a generic class the export names in full, which is no model of the interface's)
      { name: "target_reverse", key: "targetReverse", sources: [{ model: "SameEntity[Person]", field: "target", viaReified: false }] },
    ]),
    Place: model("Place", "Entity", [], []),
    SameEntity: model("SameEntity", "ReifiedRelationDocument", [relation("target", [{ kind: "typeVar", name: "T", edgeModel: null }], CLAIM)]),
    SameAs: model("SameAs", "Document", [relation("entities", [person], CLAIM), relation("witnesses", [person])]),
    InRole: model("InRole", "ReifiedRelation", [relation("target", [{ kind: "typeVar", name: "T", edgeModel: null }])]),
    Negative: model("Negative", "SemanticSpace", []),
    // (spaces that say something of what they hold: a "not", and one that asserts)
    Not: { ...model("Not", "SemanticSpace", []), veridical: -1, fit: "describes", logical: { not: true }, unary: true, degree: null },
    Known: { ...model("Known", "SemanticSpace", []), veridical: 1, fit: "describes", logical: null, unary: false, degree: null },
    Statement: model("Statement", "Document", []),
    Activity: model("Activity", "Document", [relation("by", [inRole]), relation("about", [person])]),
    Factoid: model("Factoid", "Document", [relation("statements", [{ kind: "document", type: "Statement", edgeModel: null }, sameEntity, negative])]),
  },
} as unknown as ModelDefinitions;

const ref = (id: string, label = id.toUpperCase(), mergedInto: string | null = null) => ({ type: "Person", id, label, mergedInto });
const same = (id: string, label: string, others: string[], argument: string | null = null) => ({
  type: "SameEntity",
  id,
  label,
  argument,
  meta: { semanticSpaces: [] },
  target: [ref("a"), ...others.map((other) => ref(other))],
});
const factoid = (id: string, label: string, statement: unknown) => ({ type: "Factoid", id, label, meta: {}, statements: [statement] });

describe("where claims of identity are found", () => {
  it("knows a field that claims identity by what its marker says, not by its name", () => {
    expect(identityFields(DEFINITIONS.models.SameAs).map((field) => field.name)).toEqual(["entities"]);
    expect(identityFields(DEFINITIONS.models.Activity)).toEqual([]);
    const own = model("Alias", "Document", [relation("of", [person], [{ name: "MyClaim", identityClaim: true }])]);
    expect(identityFields(own).map((field) => field.name)).toEqual(["of"]);
    expect(identityFields(undefined)).toEqual([]);
  });

  it("looks through the reverse fields that can hold one, and no others", () => {
    expect(identityIncoming(DEFINITIONS, "Person")).toEqual([
      { key: "entitiesReverse", direct: true },
      { key: "statementsReverse", direct: false },
    ]);
  });

  it("asks nothing for a type that no claim can name", () => {
    expect(identityIncoming(DEFINITIONS, "Place")).toEqual([]);
    expect(identityIncoming(DEFINITIONS, "Nothing")).toEqual([]);
  });
});

describe("a claim held in a document", () => {
  it("names the others, the statement, the document, and why", () => {
    const [claim, ...rest] = claimsHeld(factoid("f1", "Charter", same("s1", "A is B", ["b"], "same seal")), "a", DEFINITIONS);
    expect(rest).toEqual([]);
    expect(claim).toEqual({
      statement: { id: "s1", type: "SameEntity", label: "A is B", mergedInto: null },
      head: { id: "f1", type: "Factoid", label: "Charter", mergedInto: null },
      spaces: [],
      said: 1,
      others: [ref("b")],
      argument: "same seal",
    });
    expect(claimHref(claim!)).toBe("/Factoid/f1?show=s1");
  });

  it("says which semantic spaces it is in, outermost first", () => {
    const inner = { type: "Negative", id: "n2", contents: [same("s1", "A is not B", ["b"])] };
    const [claim] = claimsHeld(factoid("f1", "Charter", { type: "Negative", id: "n1", contents: [inner] }), "a", DEFINITIONS);
    expect(claim!.spaces).toEqual(["Negative", "Negative"]);
    expect(claim!.said).toBe(0);
    expect(claim!.argument).toBeUndefined();
  });

  it("is read by the walk over the path built from what holds it: asserted, denied, or in its spaces", () => {
    const of = (statement: unknown) => claimsHeld(factoid("f1", "Charter", statement), "a", DEFINITIONS)[0]!;
    const inside = (space: string, held: unknown) => ({ type: space, id: `${space}-1`, contents: [held] });
    expect(of(inside("Not", same("s1", "A is not B", ["b"])))).toMatchObject({ spaces: ["Not"], said: -1 });
    expect(of(inside("Not", inside("Not", same("s1", "A is B", ["b"]))))).toMatchObject({ spaces: ["Not", "Not"], said: 1 });
    expect(of(inside("Known", same("s1", "A is B", ["b"])))).toMatchObject({ said: 1 });
    expect(of(inside("Negative", same("s1", "A may be B", ["b"])))).toMatchObject({ said: 0 });
    // (a form's value: nothing has an id yet)
    const unsaved = { type: "Factoid", label: "New", statements: [{ type: "Not", contents: [{ ...same("", "x", ["b"]), id: undefined }] }] };
    expect(claimsHeld(unsaved, "a", DEFINITIONS)[0]).toMatchObject({ said: -1 });
  });

  it("takes a node's stored path over the one it would build", () => {
    const stored = {
      ...same("s1", "A is not B", ["b"]),
      meta: { path: [{ kind: "document", type: "Factoid", id: "f1", field: "statements" }, { kind: "space", type: "Not", id: "n", field: "contents" }] },
    };
    expect(claimsHeld(factoid("f1", "Charter", stored), "a", DEFINITIONS)[0]).toMatchObject({ spaces: ["Not"], said: -1 });
    // (a space the models do not know: in its spaces, never joining)
    const gone = { ...stored, meta: { path: [{ kind: "space", type: "Gone", id: "g", field: "contents" }] } };
    expect(claimsHeld(factoid("f1", "Charter", gone), "a", DEFINITIONS)[0]).toMatchObject({ spaces: ["Gone"], said: 0 });
  });

  it("is not made by a statement that names other entities, nor by a field that claims nothing", () => {
    const others = { ...same("s1", "C is B", []), target: [ref("c"), ref("b")] };
    expect(claimsHeld(factoid("f1", "Charter", others), "a", DEFINITIONS)).toEqual([]);
    const role = { type: "InRole", id: "r1", target: [ref("a"), ref("b")] };
    expect(claimsHeld({ type: "Activity", id: "x", label: "X", by: [role] }, "a", DEFINITIONS)).toEqual([]);
  });

  it("keeps an entity that was merged as it is named, with what it was merged into", () => {
    const merged = { ...same("s1", "A is B", []), target: [ref("a"), ref("b", "B", "a")] };
    const [claim] = claimsHeld(factoid("f1", "Charter", merged), "a", DEFINITIONS);
    expect(claim!.others).toEqual([{ type: "Person", id: "b", label: "B", mergedInto: "a" }]);
  });
});

describe("a claim that is a document's own relation", () => {
  const listed = {
    type: "SameAs",
    id: "s1",
    label: "A is C",
    meta: { headNodeId: "f1", headNodeType: "Factoid", semanticSpaces: ["Negative"] },
  };
  const read = { type: "SameAs", id: "s1", label: "A is C", meta: { headNodeLabel: "Charter" }, entities: [ref("a"), ref("c")], witnesses: [ref("w")] };

  it("takes its spaces and its document from the list, and the entities it names from the statement read in full", () => {
    expect(claimDirect(listed, read, "a", DEFINITIONS)).toEqual([
      {
        statement: { id: "s1", type: "SameAs", label: "A is C", mergedInto: null },
        head: { id: "f1", type: "Factoid", label: "Charter" },
        spaces: ["Negative"],
        // (a plain space: in its spaces)
        said: 0,
        others: [ref("c")],
        argument: undefined,
      },
    ]);
  });

  it("keeps a label that is not there as none, of the statement, the document and the others: never an id", () => {
    const bare = { ...read, label: "", meta: {}, entities: [ref("a"), { type: "Person", id: "c" }] };
    const [claim] = claimDirect({ ...listed, label: undefined }, bare, "a", DEFINITIONS);
    expect(claim!.statement.label).toBeNull();
    expect(claim!.head).toEqual({ id: "f1", type: "Factoid", label: null });
    expect(claim!.others).toEqual([{ type: "Person", id: "c", label: null, mergedInto: null }]);
  });

  it("is its own document when it is a head, and links to its own page", () => {
    // (a head's reference has no head: isHeadNode true, headNodeId and headNodeType null)
    const head = { ...listed, meta: { isHeadNode: true, headNodeId: null, headNodeType: null, semanticSpaces: [] } };
    const [claim] = claimDirect(head, read, "a", DEFINITIONS);
    expect(claim!.head).toEqual({ id: "s1", type: "SameAs", label: "A is C" });
    expect(claimHref(claim!)).toBe("/SameAs/s1");
  });

  it("is read by the walk over its stored path", () => {
    const path = [{ kind: "document", type: "Factoid", id: "f1", field: "statements" }, { kind: "space", type: "Not", id: "n", field: "contents" }];
    const [claim] = claimDirect({ ...listed, meta: { ...listed.meta, semanticSpaces: ["Not"], path } }, read, "a", DEFINITIONS);
    expect(claim).toMatchObject({ spaces: ["Not"], said: -1 });
    const [asserted] = claimDirect({ ...listed, meta: { ...listed.meta, semanticSpaces: ["Known"], path: [path[0], { ...path[1], type: "Known" }] } }, read, "a", DEFINITIONS);
    expect(asserted).toMatchObject({ said: 1 });
  });

  it("is none where the statement names the entity only in another of its fields", () => {
    expect(claimDirect(listed, { ...read, entities: [ref("b"), ref("c")], witnesses: [ref("a")] }, "a", DEFINITIONS)).toEqual([]);
  });
});

describe("the claims as the page shows them", () => {
  const plain = claimsHeld(factoid("f1", "Charter", same("s1", "A is B", ["b"])), "a", DEFINITIONS);
  const again = claimsHeld(factoid("f2", "Roll", same("s2", "A is B again", ["b"])), "a", DEFINITIONS);
  const denied = claimsHeld(factoid("f3", "Letter", { type: "Negative", id: "n", contents: [same("s3", "A is not B", ["b"])] }), "a", DEFINITIONS);
  const other = claimsHeld(factoid("f4", "Will", { type: "Negative", id: "n", contents: [same("s4", "A is not C", ["c"])] }), "a", DEFINITIONS);

  it("puts the statements about one entity together, those said plainly before those in a space", () => {
    const groups = grouped([...denied, ...plain, ...other, ...again]);
    expect(groups.map((group) => [group.other.id, group.spaces.join("/"), group.claims.map((claim) => claim.statement.id)])).toEqual([
      ["b", "", ["s1", "s2"]],
      ["b", "Negative", ["s3"]],
      ["c", "Negative", ["s4"]],
    ]);
    expect(byContext(groups).map((context) => [context.spaces, context.groups.map((group) => group.other.id)])).toEqual([
      [[], ["b"]],
      [["Negative"], ["b", "c"]],
    ]);
  });

  it("counts a statement once, though two reverse fields lead to it", () => {
    expect(grouped([...plain, ...plain])[0]!.claims).toHaveLength(1);
  });

  it("puts a statement that names two others under each", () => {
    const three = claimsHeld(factoid("f1", "Charter", same("s1", "All one", ["b", "c"])), "a", DEFINITIONS);
    expect(grouped(three).map((group) => group.other.id)).toEqual(["b", "c"]);
  });

  it("says which entities are said to be the same and, in a space, something else", () => {
    expect([...contested(grouped([...plain, ...denied, ...other]))]).toEqual(["b"]);
    expect(contested(grouped([...plain, ...other])).size).toBe(0);
  });

  const different = claimsHeld(factoid("f5", "Deed", { type: "Not", id: "n5", contents: [same("s5", "A is not B", ["b"])] }), "a", DEFINITIONS);
  const twice = claimsHeld(
    factoid("f6", "Roll", { type: "Not", id: "n6", contents: [{ type: "Not", id: "n7", contents: [same("s6", "A is B", ["b"])] }] }),
    "a",
    DEFINITIONS,
  );

  it("joins a claim its spaces assert with those said plainly, and gives one they deny apart, before those in spaces", () => {
    const groups = grouped([...denied, ...different, ...twice, ...plain]);
    expect(groups.map((group) => [group.other.id, group.said, group.spaces.join("/"), group.claims.map((claim) => claim.statement.id)])).toEqual([
      ["b", 1, "", ["s6", "s1"]],
      ["b", -1, "", ["s5"]],
      ["b", 0, "Negative", ["s3"]],
    ]);
    expect(byContext(groups).map((context) => [context.said, context.spaces])).toEqual([
      [1, []],
      [-1, []],
      [0, ["Negative"]],
    ]);
    // (said to be the same, and said to be different)
    expect([...contested(grouped([...plain, ...different]))]).toEqual(["b"]);
    // (said to be the same only in Not[Not[...]], and nothing else: not contested)
    expect(contested(grouped(twice)).size).toBe(0);
  });
});

describe("the cluster of an entity", () => {
  const member = (id: string, distance: number, through: string[] = []) => ({ type: "Person", id, label: id.toUpperCase(), mergedInto: null, distance, through });
  const claimOf = (id: string, a: string, b: string, spaces: string[] = [], head = "f1") => ({
    id,
    type: "SameEntity",
    label: `${a} is ${b}`,
    head: { type: "Factoid", id: head, label: "Charter" },
    spaces,
    between: [a, b] as [string, string],
    argument: null,
  });
  const cluster: Cluster = {
    entity: { type: "Person", id: "a", label: "Ann" },
    steps: "all",
    members: [member("b", 1), member("c", 2, ["b"]), member("d", 3, ["b", "c"])],
    size: 4,
    warningSize: 5,
    large: false,
    claims: [claimOf("s1", "a", "b"), claimOf("s2", "b", "c"), claimOf("s3", "c", "d")],
    inSpaces: [claimOf("s4", "a", "c", ["Negative"])],
    saidDifferent: [claimOf("s5", "b", "d", ["Not"])],
    truncated: false,
  };

  it("names those the entity is the same as only through others, with the way to each", () => {
    expect(further(cluster).map((found) => [found.member.id, found.through.map((step) => step.label)])).toEqual([
      ["c", ["B"]],
      ["d", ["B", "C"]],
    ]);
    expect(further({ ...cluster, members: [member("b", 1)] })).toEqual([]);
  });

  it("gives each statement in a space with the two members it is about, the entity itself among them", () => {
    const [dispute] = disputes(cluster);
    expect(dispute.claim.spaces).toEqual(["Negative"]);
    expect(dispute.between.map((ref) => [ref.id, ref.label, ref.type])).toEqual([
      ["a", "Ann", "Person"],
      ["c", "C", "Person"],
    ]);
    expect(disputes({ ...cluster, inSpaces: [] })).toEqual([]);
  });

  it("gives each claim that two members are different apart, with the two it is about", () => {
    const [different] = saidDifferent(cluster);
    expect(different.claim.id).toBe("s5");
    expect(different.between.map((ref) => [ref.id, ref.label])).toEqual([
      ["b", "B"],
      ["d", "D"],
    ]);
    // (not among the claims in spaces that neither assert nor deny)
    expect(disputes(cluster).map((dispute) => dispute.claim.id)).toEqual(["s4"]);
    expect(saidDifferent({ ...cluster, saidDifferent: [] })).toEqual([]);
  });

  it("keeps no label as none, for the chip to name by its class, never the id", () => {
    const unlabelled: Cluster = {
      ...cluster,
      entity: { type: "Person", id: "a", label: null },
      members: [{ ...member("b", 1), label: null }, member("c", 2, ["b"])],
      saidDifferent: [claimOf("s5", "a", "x")],
    };
    expect(further(unlabelled)[0]!.through).toEqual([{ id: "b", type: "Person", label: null }]);
    expect(saidDifferent(unlabelled)[0]!.between).toEqual([
      { id: "a", type: "Person", label: null },
      // (one not in the cluster as read: no type and no label, and not its id)
      { id: "x", type: "", label: null },
    ]);
    expect(included(unlabelled, "one")).toEqual([{ type: "Person", id: "b", label: null }]);
  });

  it("links a claim to its place in its document, or to its own page", () => {
    expect(clusterClaimHref(cluster.claims[0])).toBe("/Factoid/f1?show=s1");
    expect(clusterClaimHref({ ...claimOf("s9", "a", "b", [], "s9"), type: "Alias", head: { type: "Alias", id: "s9", label: "x" } })).toBe("/Alias/s9");
  });

  it("is something to show only when it has a member", () => {
    expect(hasCluster(cluster)).toBe(true);
    expect(hasCluster({ ...cluster, members: [], size: 1 })).toBe(false);
    expect(hasCluster(null)).toBe(false);
    expect(hasCluster(undefined)).toBe(false);
  });

  it("reads from the page's address whether to include the others, and how far", () => {
    expect(stepsOf("all")).toBe("all");
    expect(stepsOf("one")).toBe("one");
    expect(stepsOf(["one", "all"])).toBe("one");
    expect(stepsOf(undefined)).toBeNull();
    expect(stepsOf("")).toBeNull();
    expect(stepsOf("yes")).toBeNull();
  });
});

describe("what to warn of before two are merged", () => {
  const ref = (id: string) => ({ id, type: "Person", label: id.toUpperCase() });
  const claim = (id: string, said: 1 | 0 | -1, others: string[], spaces: string[] = []): Claim => ({
    statement: { id, type: "SameEntity", label: id },
    head: { id: "f1", type: "Factoid", label: "Charter" },
    spaces,
    said,
    others: others.map(ref),
  });
  const member = (id: string, distance = 1) => ({ ...ref(id), mergedInto: null, distance, through: [] });
  const clusterOf = (entity: string, members: string[], more: Partial<Cluster> = {}): Cluster => ({
    entity: ref(entity),
    steps: "all",
    members: members.map((id) => member(id)),
    size: members.length + 1,
    warningSize: 4,
    large: false,
    claims: [],
    inSpaces: [],
    saidDifferent: [],
    truncated: false,
    ...more,
  });
  const denial = (id: string, a: string, b: string) => ({
    id,
    type: "SameEntity",
    label: `${a} is not ${b}`,
    head: { type: "Factoid", id: "f2", label: "Other charter" },
    spaces: ["Not"],
    between: [a, b] as [string, string],
    argument: null,
  });

  it("gives the claims that say the two are different, and those about the two in a space, each once", () => {
    const claims = [
      claim("s1", -1, ["b"]),
      claim("s1", -1, ["b"]),
      claim("s2", -1, ["c"]),
      claim("s3", 0, ["b"], ["Hypothetical"]),
      claim("s4", 1, ["b"]),
    ];
    const found = mergeWarnings("a", "b", claims, []);
    expect(found.different.map((each) => each.statement.id)).toEqual(["s1"]);
    expect(found.disputed.map((each) => each.statement.id)).toEqual(["s3"]);
    expect(hasMergeWarnings(found)).toBe(true);
    // (without the clusters, nothing is said of the group)
    expect([found.large, found.truncated, found.contradictions]).toEqual([false, false, []]);
  });

  it("says how large the group the two make is, from both clusters, and whether it is large", () => {
    const small = mergeWarnings("a", "b", [], [clusterOf("a", ["c"]), clusterOf("b", ["d"])]);
    expect(small.size).toBe(4);
    expect(small.large).toBe(false);
    expect(hasMergeWarnings(small)).toBe(false);
    const large = mergeWarnings("a", "b", [], [clusterOf("a", ["c", "e"]), clusterOf("b", ["d", "c"])]);
    expect(large.size).toBe(5);
    expect(large.large).toBe(true);
    // (one that could not be read: the other counts)
    expect(mergeWarnings("a", "b", [], [null, clusterOf("b", ["c", "d", "e"])]).large).toBe(true);
    expect(mergeWarnings("a", "b", [], [null, null]).large).toBe(false);
    expect(mergeWarnings("a", "b", [], [clusterOf("a", [], { truncated: true })]).truncated).toBe(true);
  });

  it("gives the claims in either cluster that two members are different, each once, and none already said", () => {
    const a = clusterOf("a", ["b", "c"], { saidDifferent: [denial("s9", "a", "b"), denial("s8", "b", "c")] });
    const b = clusterOf("b", ["a", "c"], { saidDifferent: [denial("s8", "c", "b")] });
    const found = mergeWarnings("a", "b", [claim("s9", -1, ["b"])], [a, b]);
    expect(found.different.map((each) => each.statement.id)).toEqual(["s9"]);
    expect(found.contradictions.map(({ claim, between }) => [claim.id, between.map((each) => each.id)])).toEqual([
      ["s8", ["b", "c"]],
    ]);
  });
});
