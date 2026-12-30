# Manual Smoke Checklist

## Notes tab

- [ ] Open Notes tab successfully
- [ ] Create a note without a linked task
- [ ] Create a note with a linked task
- [ ] Verify linked task metadata appears in note card
- [ ] Search by note title
- [ ] Search by note body
- [ ] Search by tag
- [ ] Click Edit once and verify editor opens immediately
- [ ] Click Save once and verify note updates immediately
- [ ] Click Cancel once and verify editor closes immediately
- [ ] Click Delete once and verify confirm state appears immediately
- [ ] Click Confirm delete once and verify note disappears immediately
- [ ] Click Open Note from Home and verify matching note auto-expands in Notes

## Home tab

- [ ] Recent Activity displays two columns
- [ ] Recent Tasks renders task activity correctly
- [ ] Recent Notes renders note title, preview, timestamp
- [ ] Open Task from Home stores selection correctly
- [ ] Open Note from Home stores selection correctly

## Board tab

- [ ] Open Task from Home and switch to Board
- [ ] Verify the selected task is preselected immediately
- [ ] Verify Board shows "Opened from Home dashboard." when applicable
- [ ] Save task changes successfully
- [ ] Mark task done successfully
- [ ] Add task note successfully
- [ ] Verify task note history updates
- [ ] Verify time logged total updates

## Regression checks

- [ ] No two-click behavior on edit/save/delete
- [ ] No infinite rerun behavior
- [ ] No broken selectbox rendering
- [ ] No missing form submit warnings
- [ ] No import errors on app startup

## Settings tab
- [ ] Stale task threshold initially displays 3 days
- [ ] Moving the slider does not affect the Board before saving
- [ ] Save Settings displays a success message
- [ ] The Board uses the saved threshold immediately
- [ ] An unsaved slider value survives normal reruns
- [ ] Reset to defaults restores the active threshold to 3 days
- [ ] Reset to defaults restores the slider to 3 days
- [ ] Existing immediate-apply settings still work

## Upgrade and recovery (use a disposable copy)

- [ ] Launch against a populated v2 fixture. Verify v3, a pre-upgrade snapshot and the health report.
- [ ] Open a filtered-out task from Home. Confirm it stays selected after editing a worklog.
- [ ] Log six minutes, delete the worklog, and verify its absence from Home and task totals.
- [ ] Restore it in Settings. Verify the original creation time and six minutes appear once.
- [ ] Repeat with a linked standalone note. Verify search and the task link after restore.
- [ ] Cancel a permanent deletion, then confirm it on a disposable item only.
- [ ] Verify retention is zero by default. Test a positive value only with disposable records.
- [ ] Run Daily Triage with a local model, change filters and check the snapshot remains visible.
