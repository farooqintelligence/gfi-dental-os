# SOP-006: Synthetic Patient Privacy, Access Control & Breach Escalation

**Document Type:** Standard Operating Procedure (Synthetic Demo Only)
**Version:** 1.0
**Notice:** Contains no real patient, clinic, or clinical-certification data.

## Role-Based Access & Workstation Hygiene
- Enforce least-privilege role-based access control so front-desk staff view only scheduling and billing fields required for their duties.
- Require MFA on all administrative accounts and configure workstation auto-lock timeout at 3 minutes of inactivity.
- Non-production testing environments must use synthetic-only demo data with zero real patient records or identifiers.

## Record Release Consent & Breach Escalation
- Require a signed record release consent form and caller identity verification before releasing dental records to an external specialist.
- Any staff member who suspects unauthorized disclosure or a privacy breach must escalate internally to the clinic privacy lead within 1 hour.
- Preserve relevant audit log entries immediately without modifying timestamps or deleting records.
