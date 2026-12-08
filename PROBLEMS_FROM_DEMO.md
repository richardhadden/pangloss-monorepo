[x] Clicking THIS IS on Matches Criteria and selecting person and clicking this is the one gives an error


[x] Similar items not displayed with semantic space (http://localhost:3000/Activity/01a23c8d-7947-77e1-b0e8-86f004215bc8)

[x] "Said to be the same" view option: view all should be combined views (*one* timeline/grouping, not separate per person); the "Show what is said of them on this page:" should be a radio button instead (appropriately styled)

Divide meta statements (said to be the same etc.) from actual statements

[x] Similarity view: only show on documents page; or entity, if really high probability (useful to see duplicates??)

[x] When viewing expanded reified relation on entity page, the entity that *is* the page being viewed should be highlighted and not a link

[x] Statements compared do not need "cited version
1
cited hash": http://localhost:3000/compare/Commendation/01a23c8d-787e-72d4-a34c-a69c5ae5533e/01a23c8d-7e63-776a-ab02-612dba3557f0

[x] Internal type names "PGCitation" shouldn't be shown... Change with translation file, or have a name somewhere?

NegativeExpectation etc. does not need Similarity... perhaps we need an opt-out of this?


[x] Confusion with buttons not being part of chip --- in a context where there's a "use this"/"pick this"/"this one" button, make the chip not a link to the page, but make the "use this" etc. part of the chip. It's normally in a context where you don't want to move away from this anyway.

Negative Expectation type... :
Statement *

    An expectation is of a statement that is denied (said not to have happened) or prescribed (ordered, forbidden, wished): the Childhood “Childhood of Louis the Pious, 16 June 778 – 791 (julian)” is asserted as it stands (it is said to have happened), so there is nothing to have expected of it. Cite a statement inside a space that denies it (a “not”), or one that prescribes it

  Should constrain search to *Not* semantic space statements. ---- imposisble to know otherwise, and a complete waste of time

[x] ![not a nice looking thing](image.png) This doesn't look great --- hard to read, more spacing, and dividers: also, "Is it worth recording?" what does this mean?


[x] Grounds of a negative expectation can be the negative expectation itself, which fails to save (correctly), but it shouldn't be an option

[x] How expectation failed: these things need better and more explatory labels

[x] "Cite a Statement" quick lookup box is fine, but style is wrong for form --- and shouldn't say "QUICK SEARCH" -- this is label for front page only (even if fine to reuse the mechanism)

[x] Similar: default/all types dropdowns should be in bar, and properly styled

A bad id in an item's URL (e.g. one character short, /Factoid/01a23dfa-7cea-745c-88b2-4895f2a6357) shows the raw pydantic error ([{"type":"uuid_parsing","loc":["path","id"],...}]) instead of a plain "no such item: the address is not a valid id" page; should just 404?

Excepted and not there is weird to view from Entity page, remove: http://localhost:3000/Group/01a23c8d-74ff-74c3-9428-d5a944e53f3d

[x] List view page should be ordered by most recently created

Move Cited as Evidence box collapsed by default

[x] Background patterns at low res look bloody awful -- change to something else!

[x] Quick Search result chips are not constrained with text size (flow off side of page)

[x] Typology type can be a type of itself??

[x] Chip content when very long just fits on page, but is too long when nav bar pinned open, causing page overflow

[x] Should reduce font size for very long labels: http://localhost:3000/Factoid/01a23dfa-7cea-745c-88b2-4895f2a63573?show=01a23dfa-7cef-735e-bb92-593d44870fb3

Labels should allow and display line breaks
