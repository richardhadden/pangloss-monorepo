# Entering what a source says

A page for the people who enter data, to be handed on by a project. (For the people who write the models:
[Statements that are not simply asserted](README.md).)

**The names on this page are examples.** Your project chooses its own names for the kinds of statement ("Order",
"Licence") and for the ways a statement can be held ("Not", "Perhaps", "Reported"). The ideas are the same whatever
they are called; ask whoever set up the project which names it uses.

## 1. In a paragraph

Everything in the database is what a source says. A statement on its own is something the source says happened.
When the source says that someone ordered, asked for, promised, intended or allowed something, choose that kind of
statement, and put what was ordered (asked for, promised...) inside it as a statement of its own: the database knows
that what is inside did not necessarily happen. If the source says that something did *not* happen, mark it "Not";
if it says that it might have happened, put it under "Perhaps". How sure *you* are of your reading is something else,
and has its own place.

Because of this, the database can show you where two sources contradict each other, and whether an order was
carried out or a permission used, without your having to look for them.

## 2. Three things that are easy to get wrong

1. **"Not" is the source saying it did not happen.** Leaving a statement out says nothing at all. If the chronicle
   says "the king did not come", enter the coming and mark it "Not".
2. **"Perhaps" is the source hedging, not you.** Use it when the source says "it is said", "perhaps", "it may be
   that". Your own doubt about a reading goes where the project records certainty, not in "Perhaps".
3. **A reason is often only alleged.** A punishment "for treason" says the treason was alleged, unless the source
   itself says it happened. If your project offers a way to mark something as alleged, it offers it there.

## 3. How it looks in the form

- **Choose the kind of statement by what the source tells.** Under a document's statements, the add button opens a
  menu of the kinds of statement. If the source tells of an order, choose "Order": a form for the order opens, with
  who gave it, to whom, and a place for **what was ordered**. You never choose anything more for that: whatever you
  put there counts as ordered, not as done.
- **What was ordered goes inside**, as a statement of its own: "the bridge is burnt", "the captain goes to York". Fill
  it in as you would if it had happened. The database keeps it apart from what did happen.
- **"Not"** is a button in the bar of a statement. Press it and the statement is drawn inside a band named "Not":
  the source says it did not happen. Press it again to take it out. Inside an order, "Not" means "ordered *not* to".
- **"Perhaps"** and the other ways a statement can be held are headings in the same menu: below the kinds of
  statement on their own, each heading ("Perhaps", "Reported") lists the same kinds again. Choose from under the
  heading. A "Perhaps" may have a small menu in its bar for how likely the source makes it (impossible, unlikely,
  possible, likely, expected); leave it empty if the source does not say.

Each band has its own colour and, over it, a faint pattern: diagonal lines for "not", cross-hatching for what is
forbidden, horizontal lines for what is ordered or allowed, dots for what might be.

## 4. Worked examples

**"In 1214 the captain burnt the bridge at Wexcombe."** A plain statement: add a "Burning" with the captain and the
bridge, and the date. Nothing else to choose.

**"The king ordered the captain to burn the bridge."** Add an "Order": the king gave it, the captain received it. In
"what was ordered", add a "Burning" by the captain, of the bridge. Do not add a second, plain "Burning": the source
does not say it happened.

**"The king forbade anyone to burn the bridge" (or "ordered that the bridge not be burnt").** Add an "Order" as
before; in "what was ordered", add the "Burning" and press "Not" on it. The page will mark it "Forbidden".

**"The chronicle denies that the king ever gave such an order."** Add the "Order" with what was ordered inside it,
then press "Not" on the order itself. The source denies the order, and so says nothing of whether the bridge was
burnt: that is what the database will take from it.

**"Some say the bridge was burnt by the captain's men."** Choose "Burning" from under "Reported" (or "Perhaps", if
that is how your project names hearsay), and fill it in. If the source says how likely, choose it in the small menu.

## 5. What the marks on a page mean

Where a statement is shown away from its document (in a list, in search results, among what refers to a person or a
place), a small mark says how the source holds it:

| Mark | Means |
|---|---|
| (none) | The source says it happened |
| Denied | The source says it did not happen |
| Reported | Told as heard or believed, not asserted. Hover over the mark for how likely, where one was given |
| Reported not | Told as heard or believed not to have happened |
| Prescribed | Ordered, or allowed: it was to be done |
| Forbidden | Ordered not to be done |
| Not said either way | The source says nothing either way (the order it was part of is itself denied, for example) |

A statement inside a plain "Reported", with no likelihood, has no mark: its band already says it. On a document's
own page, "According to" with the source under the title says whose claim everything in it is.

## 6. What you get for it

On the page of a statement that can be compared (your project decides which kinds can), a section after its contents
lists the other statements that tell of the same thing, and how they stand to this one. Its heading is **"Compared"**,
or **"Carried out?"** on the page of something ordered or allowed (open what was ordered, inside the order, to see
it).

Each row says, in this order:

- **the relation**, such as "Agrees", "Disagrees" (with the details they differ on: "on Place"), "Contradicts",
  "Supports", "In tension", "Carried out", "Carried out otherwise" (with what was missed: "(When: late)"), "Not
  carried out", "Breached", "Complied with", "Permission used", "Conflicts";
- "Reported", where the other statement only reports it;
- the other statement, as a chip you can open, with "according to" and its source;
- "within the same source" or "within the same document", where that is so (a source may contradict itself);
- "Judged", and by whom, where someone has already given a verdict on the pair.

Pairs that were superseded, or that someone judged to be two events, are folded behind a line such as "2 more,
superseded" or "1 judged two events": click it to see them. Under **"If these are the same Person"** come pairs that
would be one event if two people (or places) were one: the two as chips, how alike they are, and, when you are
logged in, "Compare, or merge", which opens the page for merging them.

**Click the relation** to open the page of the two statements side by side:

- at the top, what is said of the pair, and for an order said to be carried out, each detail met or missed;
- the two side by side, the order first, each headed by its chip and its source, row by row, with what differs
  marked; then the details only one of them has;
- **"Your judgement"** (when you are logged in): choose the verdict that you think is right. Only the verdicts that
  fit the pair are offered: for two accounts, Agrees, Disagrees, Two events; for an order and what came of it,
  Carried out, Carried out otherwise, Not carried out, Done but not carried out, Two events; for a prohibition,
  Breached, Complied with, Two events; for a permission, Permission used, Two events. For "Disagrees" and "Carried
  out otherwise" tick the details they differ on, or the ones that were missed (those the comparison found are
  ticked already). Add a note if you like, and press **Record**;
- **"Judgements"**, every verdict given on the pair, newest first, with who and when. A verdict cannot be edited: if
  you change your mind, record a new one, which, being the newest, decides; the old one stays as a record of what was
  said. You can delete one.

Your verdict takes the place of what the database worked out, for everyone, and teaches it: once enough verdicts are
given, it learns from them to tell one event from two, and an order carried out from another matter.

**"Similar"**, the section that lists items like the one on the page, labels each statement it lists with the same
relation, and has two checkboxes in its head: **"Only what the sources assert"** and **"Only what stands against
this"** (what disagrees with it, contradicts it, or says it was not carried out or was breached).
