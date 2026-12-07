# Events (EVT)

## Attendance

### EVT-1: An event's attendee list shows every member who said yes.
Blocks don't change who appears (BLK-3).

```text
### Not a rule: a heading inside a code block
```

#### Example
A member who said yes and then no drops off the list.

## Schema

<!-- spec-generated: npm run spec:schema -->
| column | type |
|---|---|
| attending | boolean, previously "maybe"; no longer null |
<!-- /spec-generated -->

### EVT-2: An event has one host.
