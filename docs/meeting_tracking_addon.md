# Meeting Tracking Add-on

## Goal
Extend the existing meeting microservice without changing the current meeting flow.

The system must track:
- Which app initiated the meeting/request
- App ID
- Meeting ID
- Initiator/teacher ID
- Student/participant app ID
- Join and leave timestamps in IST
- Multiple join/leave sessions for the same participant in the same meeting

## 1. Meeting Start / Initiation API

When a teacher/user starts a meeting, the existing meeting-start POST API should additionally receive/store:

```json
{
  "meeting_id": "unique-meeting-id",
  "initiator_id": "teacher-or-host-id",
  "app_name": "source-app-name",
  "app_id": "source-app-id"
}
```

Every meeting must have its own unique `meeting_id`.

The `meeting_id` should be created when the meeting is created and then passed with subsequent meeting-related API requests.

## 2. Participant Join API

When a student/participant joins the meeting, the existing participant/join API should additionally receive:

```json
{
  "meeting_id": "unique-meeting-id",
  "participant_id": "student-app-user-id",
  "app_id": "source-app-id"
}
```

The participant ID must come from the app and be associated with the specific `meeting_id`.

## 3. Database Structure

Keep meeting-level information separate from participant session information.

### Meetings
Store:
- `meeting_id` — unique ID for the meeting
- `initiator_id` — teacher/host ID
- `app_name`
- `app_id`
- `created_at` — IST

### Meeting Sessions
Store one record for every join session:
- `session_id` — unique session ID
- `meeting_id`
- `participant_id`
- `app_id`
- `joined_at` — IST
- `left_at` — IST, nullable while the participant is still in the meeting

This allows the same participant to join, leave, and join again without overwriting the previous session.

Example:

| session_id | meeting_id | participant_id | joined_at | left_at |
|---|---|---|---|---|
| S1 | M100 | ST01 | 10:05 IST | 10:30 IST |
| S2 | M100 | ST01 | 10:35 IST | 11:00 IST |

## 4. IST Timestamp Requirement

All meeting-related timestamps must be stored in Indian Standard Time (IST / `Asia/Kolkata`).

Store timezone-aware timestamps rather than plain local-time strings.

Required timestamps:
- Meeting creation/start time
- Participant join time
- Participant leave time

`left_at` remains `NULL` until the participant leaves.

## 5. Rejoin Handling

Do NOT update the previous session when a participant rejoins.

Every new join creates a new `MeetingSession` record.

Flow:

```text
Meeting Created
      ↓
meeting_id generated
      ↓
Teacher starts meeting
      ↓
Store meeting_id + initiator_id + app_name + app_id
      ↓
Student joins
      ↓
Create session with joined_at
      ↓
Student leaves
      ↓
Update that session's left_at
      ↓
Student rejoins
      ↓
Create a NEW session
```

## 6. Important API Rule

The existing APIs should remain backward-compatible wherever possible. Add the new fields to the existing request payloads rather than creating an entirely separate meeting system.

At minimum, the backend must be able to answer:

1. Which app created/initiated the meeting?
2. Who initiated the meeting?
3. What is the meeting ID?
4. Which participant joined?
5. When did each participant join?
6. When did each participant leave?
7. How many times did a participant rejoin?
8. Which app/user ID was supplied by the participant app?

## 7. Example Complete Flow

Teacher starts meeting:

```text
meeting_id = M1001
initiator_id = T501
app_name = SchoolApp
app_id = APP01
```

Student joins:

```text
meeting_id = M1001
participant_id = S101
app_id = APP01
joined_at = 10:15 IST
```

Student leaves:

```text
left_at = 10:45 IST
```

Student joins again:

```text
meeting_id = M1001
participant_id = S101
joined_at = 10:50 IST
```

This creates a second session instead of modifying the first one.

## Implementation Summary

Modify the existing meeting microservice to add:
- `meeting_id`
- `initiator_id`
- `app_name`
- `app_id`
- `participant_id`
- IST-based `joined_at`
- IST-based `left_at`
- Separate session records for every join/rejoin

The existing meeting functionality should continue working; this add-on only introduces meeting identity, app/user identification, and detailed participant attendance/session tracking.
