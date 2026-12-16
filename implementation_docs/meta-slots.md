# Meta slots: extra metas on a model class 🚧

**Status: built in `pangloss_models` (`meta_slots.py`, 32 tests, with the warning for an unregistered slot). `pangloss_interface` uses it: `InterfaceMeta(colour=...)` (see [below](#interfacemeta-built)); `card`, `view` and `edit` are not built.**
The first users are `pangloss-zotero` (`_zotero_meta`, see [Zotero](zotero.md)) and the models' own
`_protect_meta` ([Protection](#protection-a-slot-of-the-models-own)). What is below is the design; where the build
differs, it says so ("Built:").

An optional package (the interface, a search package, ...) should be able to keep its own settings for a
model class **on the class**, next to `_meta`, without `pangloss_models` knowing about it:

```python
from pangloss_interface import InterfaceMeta
from pangloss_models import Entity


class Person(Entity):
    name: str
    _interface_meta = InterfaceMeta(card="PersonCard")


class Student(Person):  # inherits Person's
    pass
```

and read it as `Person._interface_meta` (the object, typed, inherited).

(`InterfaceMeta` is read **field by field** through the parents when the models are exported, `pangloss_interface.meta.resolved_meta`: a subclass that sets only `colour` keeps its parent's `item_page`, and `False` turns a parent's component off. `Person._interface_meta` itself is still the nearest class's object. See [interface modules](interface-modules-implementation.md).)

## Why this is not just "patch it onto `_DeclaredClass`"

*Tried*, and it does not work from outside:

1. **Pydantic makes `_interface_meta = X` a private attribute.** An unannotated name with a leading
   underscore goes into `__private_attributes__` and is removed from the class namespace. Reading
   `Person._interface_meta` gives the `ModelPrivateAttr` wrapper, not `X`. (The `ClassVar` check for names a
   base declares comes *after* the private-name check in `inspect_namespace`, so adding the name to
   `__class_vars__` of the bases does not help.) The value is at
   `Person.__private_attributes__["_interface_meta"].default`.
2. **Each model kind defines its own `__pydantic_init_subclass__`** (`Entity`, `Document`, `Conjunction`,
   `Trait`, `EmbeddedDocument`, `EdgeModel`, `AnnotatedValue`, `SemanticSpace`, `ReifiedRelation`, and
   `_BaseObject`), and most do not call `super()`. A hook patched onto `_DeclaredClass` is never reached.

So the hook has to be in `pangloss_models`, called from each kind. The *content* of a slot belongs to the
optional package.

## Design

### The registry (`pangloss_models/meta_slots.py`)

```python
def register_meta_slot(name: str, meta_class: type) -> None:
    """An optional package says: `name` (a leading-underscore name, ending `_meta`) on a model class
    holds an instance of `meta_class`."""


def apply_meta_slots(cls) -> None:
    """For each registered slot: find the value, check it, and set it on `cls` as a plain class
    attribute."""


def meta_slots() -> dict[str, type]: ...
```

`apply_meta_slots(cls)`, for each registered `(name, meta_class)`:

1. **Own value**: `cls.__private_attributes__.get(name)`; its `.default`, if the class set one in its own
   body (not inherited: compare with the parent's private attribute, as `__private_attributes__` is
   merged from the bases).
2. **Check**: if the own value is not an instance of `meta_class`, raise `PanglossMetaError` naming the
   class and the slot (at class creation, so the mistake is at the line that made it).
3. **Inherit**: if there is no own value, use the value the nearest parent has (`cls.__mro__[1:]`, the
   first with `name` in its `__dict__`), else `None`.
4. **Set**: `setattr(cls, name, value)`. This is what `Entity` already does with `cls._meta`. The result is
   a real class attribute, so `Person._interface_meta` is the object (and shadows the private-attribute
   wrapper, which is why the value is also set when it is `None`).

It has no merge rules: a subclass's value **replaces** its parent's. That is the right thing for "which
component", and enough for settings that are one object. A slot that wants fields to accumulate through
the hierarchy can make its meta a `BaseMeta` of `pydantic_meta_kit` and merge in its own accessor (see
"Later").

### Calling it

**Built:** there is one hook, not one per kind: `_DeclaredClass.__pydantic_init_subclass__` calls
`apply_meta_slots(cls)` (all the kinds end up there; the "most do not call `super()`" below was true of an
earlier version). The rest of this section is the design as first written.

Core calls `apply_meta_slots(cls)` from the one place each kind finishes setting up a class: at the end of
each `__pydantic_init_subclass__` (or, if the kinds can be made to share a base hook, once). The kinds that
need it are those a user subclasses to make a model: `Document`, `Entity`, `Conjunction`, `Trait`,
`EmbeddedDocument`, `EdgeModel`, `AnnotatedValue`, `SemanticSpace`, `ReifiedRelation`.

`_BaseObject.__pydantic_init_subclass__` (which does call `super()`) is the natural single place **if** every
kind's hook calls up to it. Today most do not; changing them to `return super()...(**kwargs)` at the end is
a small edit per file, but check the ones that return early (`ReifiedRelation`).

Registering a slot after models exist: `register_meta_slot` also applies the slot to every class already
registered (`ModelRegistry._models`), so import order does not matter; for the classes that were declared
before it, the value is whatever their own private attribute holds.

### The optional package

`pangloss_interface` (light module, no heavy imports, so `models.py` can import it cheaply):

```python
# pangloss_interface/meta.py
@dataclass(frozen=True)
class InterfaceMeta:
    card: str | None = None  # name of a component, see the component map
    view: str | None = None
    edit: str | None = None


# pangloss_interface/__init__.py   (runs when the package is imported)
register_meta_slot("_interface_meta", InterfaceMeta)
```

A project that never imports `pangloss_interface` never registers the slot. A model that sets
`_interface_meta` without it being registered is an ordinary private attribute that nothing reads, and
`initialise()` says so (**Built:** [a warning](#an-unregistered-slot-is-a-warning)).

Reading: `Person._interface_meta`, or `getattr(cls, "_interface_meta", None)` for a class from before the
package was imported. The exporter (`typescript.py`) writes each model's slot into the generated
definitions (`generated/models.ts`), where the JavaScript lookup (model → component, with fallback up the
model's parents) uses it.

### Typing and stubs

A type checker does not know `_interface_meta` exists on `Entity`. Two ways, both small:

- the user annotates in the class: `_interface_meta: ClassVar[InterfaceMeta] = InterfaceMeta(...)`
  (this also keeps pydantic from treating it as private, so step 1 of "Design" would then find it as a
  plain class attribute: handle both; **built** 2026-12-09, below);
- `pangloss make-stubs` (`typestubs.py`) writes `_interface_meta: ClassVar[InterfaceMeta | None]` for
  each registered slot into the stubs.

### Tests

1. A slot set on a class is the object on the class (`Person._interface_meta is the_instance`).
2. A subclass without one inherits the nearest parent's; one with one replaces it; a class with none
   anywhere has `None`.
3. A wrong type raises `PanglossMetaError` at class creation.
4. A slot registered *after* some models were declared is applied to them.
5. An unregistered `_something_meta` is left alone.
6. Each kind (the list above) gets a test: one per kind catches a hook that was not changed.
7. `ModelRegistry._reset()` keeps registered slots (they belong to the process, not the models).

### Order of work

1. Fix `pydantic_meta_kit` first (a grandchild loses its parent's meta values, and `_meta_class` is global),
   since the hooks in the kinds read `_meta` and a slot may later want its merge rules.
2. `meta_slots.py` with the registry and `apply_meta_slots`, plus its tests on a stand-in class.
3. Call it from each kind; run the whole suite.
4. `pangloss_interface`: `InterfaceMeta`, the registration, the exporter, the stubs.

## What was built

`pangloss_models/meta_slots.py`:

- `register_meta_slot(name, meta_class)`: the name must start with `_`, end with `_meta`, and not be `_meta`; a
  name used for another class is refused (the same class again is fine). It applies the slot to the models that
  exist already. `plain_name=True` (2026-11-17) takes any name with one leading underscore, for a slot that is a
  declaration and not settings: `_derives = [DerivesEdge(...)]` of `pangloss-derived`, whose "class" is `list`.
- `apply_meta_slots(cls)`: on every declared class (traits and generic parametrisations too): the class's own
  value (either form: `_x_meta = X()`, which pydantic makes a private attribute, or `_x_meta: ClassVar[X] = X()`,
  which pydantic leaves in the class's own `__dict__` as a class variable; until 2026-12-09 the second was taken for
  no value and the inherited one, or `None`, set over it) is checked to be an instance (`PanglossMetaError` at the
  line that made the class); with none of its own, the nearest parent's is used; with none anywhere, `None`. It is
  set as a plain class attribute. (An inherited value set so is in the class's `__dict__` as a class variable of its
  own would be: the names set from a parent are kept, `__inherited_meta_slots__`, so that applying the slot again,
  as registering it again does, does not take them for the class's own.)
- `declared_slots(cls)`: **which slots the class set in its own body**. A subclass that only inherits is not in
  it. This is the answer to "a subclass's value replaces its parent's": it does, but a package can ask who *said*
  it (`pangloss-zotero` takes only a class's own `_zotero_meta` as a claim on a Zotero type).
- Slots belong to the process: `ModelRegistry._reset()` keeps them.
- `initialise()` warns of a name shaped like a slot that no slot is registered for ([below](#an-unregistered-slot-is-a-warning)).
- Not built: accumulating slots; stubs (`make-stubs`) for slots; the
  exporter writing a slot into `models.ts`. Instances do not see the slot differently from the class (tested: they
  read the class attribute).

### A slot's class refuses an option it does not have ✅

A slot's class is a frozen dataclass built on `pangloss_models.meta_options.MetaOptions` (`@dataclass(frozen=True)
class VectorsMeta(MetaOptions)`), so that `VectorsMeta(serchable=True)` is a `PanglossMetaError` naming the class being
declared, the slot's class and the option, with the nearest known option, as for every meta class
([models](models.md)). `pangloss-testing/tests/test_meta_options_refused.py` fails for a registered slot whose class
is not built on it (or on `BaseMeta`); a slot of a plain name that holds a builtin (`_derives`, a list) is left out.

### An unregistered slot is a warning

A class that sets `_something_meta = ...` (one leading underscore, ending `_meta`, not `_meta` itself) that no slot
is registered for gets a `PanglossModelWarning` at the end of `initialise()`
(`meta_slots.warn_of_unregistered_slots`, called last in `ModelRegistry.finalise`, after the `after_finalise` hooks):
a misspelt slot (`_vectrs_meta`), or the setting of an app that is not installed or not imported, would otherwise be
read by nothing, without a word. It is checked then, not when the class is made, because apps register their slots
when they are imported, and a project's models may be imported before an app is; by the end of `initialise()` every
installed app's `models` (and what they import) has been. The message names the class, the attribute, what the value
is, the registered slots it most likely meant ("Did you mean '_vectors_meta'?": first the slot whose class the value
is an instance of, then the nearest by spelling, compared without the `_` and `_meta` all slots share), and that the
app may not be installed (`INSTALLED_APPS`) or not imported before `initialise()`.

- **Once, at the class that sets it.** Pydantic keeps the attribute as a private attribute, which subclasses share; a
  subclass that does not set it again is not warned of (nor a generic's parametrisation).
- **Both forms** are looked at (`_x_meta = X(...)`, which pydantic makes private, and `_x_meta: ClassVar[X] = X(...)`,
  a class variable; the second since 2026-12-09), on model classes only: plain classes such as a `Typology` (whose
  `_typology_meta` is read by the typology) are not models and are not checked. A slot with a plain name (`_derives`)
  cannot be told from any other attribute.
- **For the language server** (`pangloss check`), the warning is at the attribute, and its fix `meta_slot_name`
  renames it to the nearest slot, when there is one.
- Not checked: a slot that *is* registered, by an app imported but not in `INSTALLED_APPS` (most apps register
  their slot when their meta class is imported, whether or not the app is installed).

### Usage: a slot of the models' own

`pangloss_models/usage.py` registers `_usage_meta = Usage(include_only_when_referenced=True | False | function of the class)`, read with `included_only_when_referenced(model)`. It is for entities brought in by the thousand, most of which nothing refers to (a Zotero library). It says something about the data and does nothing itself, so the package that brings the data in need not know who reads it. Today the interface's list pages (`list_used_only` takes it as its default) and the RDF dump do. It is inherited, `False` turns off a parent's, and a Document that says it is refused at `initialise()`.

### Protection: a slot of the models' own

`pangloss_models/protection.py` registers `_protect_meta = Protection(read_only=(...), delete_only_if="...",
delete_refused=...)`. It is for fields that something other than a person keeps up to date (the Zotero fields), and
for a model whose package has its own rule for deleting (a type of a typology).

- The **API** refuses a create that sets a `read_only` field, an update that changes one (it reads the stored
  value; leaving a field out counts as changing it), and a delete of a model whose `delete_only_if` field is not
  true: all `403`, saying which. Code that writes through Python is not stopped (trusted), so the sync can write the
  fields. The remote SDK goes through the API and is covered.
- `delete_refused` is an async function of the model and the id that gives **the reason the model cannot be deleted,
  or `None`**. The API asks it before a delete (`409` with the reason, and nothing is changed) and in `/deletable`.
  It is there because the delete of an entity that is referred to *marks it for deletion* and leaves it, which is
  wrong for a vocabulary: `pangloss_typology` gives its types the typology's rule (no subtypes, nothing has it).
  The core does not know of typologies: it asks the function. As with the fields, Python is not stopped
  (`RoleType.delete(id)` is the plain delete; `RoleTypology.delete(id)` is the rule).
- A subclass **adds** to its parents' protection (`protection_of` puts the declared values together: the fields are
  the union, the nearest `delete_only_if` and `delete_refused` win), where a slot would otherwise replace it.
- ✅ The flag is in what the interface is given (`readOnly` of a field in `pangloss_interface.meta.export_definitions`,
  typed in `interface-core/src/types/models.ts`, held together by `test_models_match_typescript.py`), and a form leaves
  such a field out (`editableFields`). It is not in `export_models()`, on purpose: that is what the migrations'
  snapshot is made from. Decided (2026-12-10): what a person cannot set is not in the form at all; it is not shown
  there read-only.

## InterfaceMeta (built)

`pangloss_interface.InterfaceMeta` (`meta.py`, registered when `pangloss_interface` is imported) has one field so far:

- `colour`: one of Tailwind's base colours except black and white (`slate`, `gray`, `zinc`, `neutral`, `stone`, `mauve`,
  `olive`, `mist`, `taupe`, `red`, `orange`, `amber`, `yellow`, `lime`, `green`, `emerald`, `teal`, `cyan`, `sky`, `blue`,
  `indigo`, `violet`, `purple`, `fuchsia`, `pink`, `rose`); anything else is a `PanglossMetaError` where the class is made.

```python
class Negative[T](SemanticSpace[T]):
    _interface_meta = InterfaceMeta(colour="rose")
```

A subclass without its own has its parent's. `export_definitions()` (what the interface builds from) adds
`interfaceMeta: {"colour": ...} | null` to each model in `generated/models.ts`; `test_models_match_typescript.py`
holds the keys and the list of colours to the TypeScript types. The interface uses the colour for the **type block**
of a model (results, console), and for the **band** of a semantic space round an item in a list. Without one:
blue for entities, green for documents, and a colour by depth for a space.

## Open questions

- ~~**Warn on an unregistered slot?**~~ Built: `initialise()` warns
  ([above](#an-unregistered-slot-is-a-warning)).
- **Slot names**: a convention (`_<package>_meta`) is enough; nothing stops two packages claiming one name.
  `register_meta_slot` should refuse a name that is taken by another class.
- **Accumulating slots**: if a slot needs `ACCUMULATE` rules, its meta is a `BaseMeta` and `apply_meta_slots`
  would merge with `parent & child` rather than replace. Do this once `pydantic_meta_kit`'s inheritance is fixed.
- **Generic classes** (`Foo[int]`): treated by pydantic as a new subclass, so the value is inherited from
  `Foo` by step 3, which is what is wanted; check it with the kinds that already special-case generics.
- **Instances**: `__private_attributes__` are copied to instances; the class attribute set in step 4 does not
  show on `instance._interface_meta` the same way. Nothing needs it, but a test should say which.
