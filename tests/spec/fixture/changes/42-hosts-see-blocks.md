# Hosts see who's blocked at their events

Issue: #42

Hosts need to seat members who've blocked each other apart, so the host's attendee list marks those pairs. Profiles stop being hidden: a block now covers messages only. Previously a block hid profiles.

## Added
### BLK-4: A host sees which attendees of their event have blocked each other.
<!-- spec-after: BLK-3 -->
The attendee list marks each such pair. Neither member sees the mark.

## Modified
### BLK-3: A block does not hide attendance from either member.
<!-- spec-base: bd0e90e7 -->
Both members still see each other in an event's attendee list. Only the host sees the mark BLK-4 describes.

## Removed
### BLK-2
<!-- spec-base: 060b345d -->
Reason: a block covers messages only, so profiles stay visible.
