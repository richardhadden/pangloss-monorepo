"""Comparison's job on the admin page (found by `pangloss_admin`, which this package does not depend on; nothing else
imports this module):

- `compare_learn`, learning from people's judgements: `pangloss compare learn` (`fits.learn`), with `dry_run` `no` or
  `yes`. Its counts are the job's counts; the lines the command prints are its report, `learnt.txt`, in the job's
  directory"""

from pangloss_admin import Choice, JobContext, JobKind

NO, YES = "no", "yes"
REPORT = "learnt.txt"


async def run_learn(context: JobContext) -> None:
    from pangloss_compare.fits import learn

    learnt = await learn(dry_run=context.options["dry_run"] == YES)
    context.progress(counts=learnt.counts())
    (context.directory / REPORT).write_text(
        "".join(f"{line}\n" for line in learnt.lines())
    )


# (the keys of `fits.Learnt.counts`, which `test_compare_admin_words.py` holds to these: written out, so that the page's
# listing does not import what learning needs)
COUNTS = (
    "judgements",
    "left_out_older",
    "left_out_changed",
    "left_out_unread",
    "left_out_itself",
    "left_out_not_compared",
    "left_out_says_nothing",
    "left_out_two_prescriptions",
    "left_out_by_rule",
    "left_out_not_the_thing",
    "left_out_not_learnt",
    "left_out_other_verdict",
    "one_event",
    "answers",
)

jobs = [
    JobKind(
        "compare_learn",
        run_learn,
        options=(Choice("dry_run", (NO, YES), NO),),
        counts=COUNTS,
    ),
]
