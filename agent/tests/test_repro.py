from factories import result, step

from specpilot.report.repro import repro_steps
from specpilot.schemas import ActionKind


def test_steps_read_like_instructions_and_skip_failed_actions():
    r = result(
        steps=[
            step(1, ActionKind.NAVIGATE, value="/accounts"),
            step(2, ActionKind.CLICK, target='button "Nope"', ok=False, ref="e9"),
            step(3, ActionKind.TYPE, target='input "Amount"', ref="e1", value="12.50", submit=True),
            step(4, ActionKind.SELECT, target='select "From"', ref="e2", value="Checking"),
            step(5, ActionKind.ASSERT_TEXT, value="Success", assertion=True),
            step(6, ActionKind.ASSERT_TEXT, value="Error", expect_present=False, assertion=True),
            step(7, ActionKind.SCROLL, value="down"),
            step(8, ActionKind.DONE, summary="done"),
        ]
    )
    assert repro_steps(r) == [
        "Open http://app.test/ in a fresh browser session.",
        "Go to /accounts.",
        'Type "12.50" into input "Amount" and press Enter.',
        'Select "Checking" in select "From".',
        'Check that the page shows "Success".',
        'Check that the page does not show "Error".',
    ]


def test_secret_looking_fields_are_masked():
    r = result(
        steps=[step(1, ActionKind.TYPE, target='input "Password"', ref="e1", value="hunter2")]
    )
    assert 'Type "***" into input "Password".' in repro_steps(r)
    assert all("hunter2" not in s for s in repro_steps(r))
