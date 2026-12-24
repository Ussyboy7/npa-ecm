# Change Management Plan — NPA-ECM

**Version:** 0.1 (starter)  
**Classification:** Internal  
**Programme owner:** Project Manager  
**Change owner:** Business Analyst / Change Manager  
**NPA change owner:** Change Management Officer  

---

## 1. Why, how, what

**Why.** NPA exists to keep Nigeria's ports moving. A correspondence that cannot be found, an approval that waits on a missing file, or a port that cannot see HQ, slows trade and weakens accountability.

**How.** Give every official paper one register, one inbox, one approval path, and one history. Keep registry control. Keep the MD as the final departmental approver. Train each role. Stand with staff for 30 days after cutover.

**What.** Move correspondence, approvals, records, and document handling from paper files and local logs onto ECM.

This plan covers people, process, and communication. It does not replace deploy, training, or helpdesk runbooks. Staff messages follow `COMMUNICATIONS_PLAN.md`: Why, then How, then What.

## 2. Scope

| In scope | Out of scope |
|----------|--------------|
| HQ divisions and secretariats | Vendor product selection |
| Pilot ports: Apapa, Rivers, Tin Can | Hardware procurement itself |
| Remaining national ports and inland depots | Source-code changes (engineering PRs) |
| Registry, officers, executives, ICT admins | Annual maintenance after handover |
| Parallel run, cutover, and 30-day hypercare | |

Coverage target follows the proposal: all NPA employees eligible (about 3,000), with a phased operational subset of about 840 staff in the first rollout wave.

## 3. Change from / change to

| Area | Current practice | ECM practice |
|------|------------------|--------------|
| Incoming mail | Paper register and physical movement | Registry capture, register, and route in ECM |
| Internal memo | File movement and wet signature | Inbox, minute, and approve on the office tray |
| Executive approval | Physical file to MD / ED | Classify, endorse, and MD approval with digital seal |
| Filing | Cabinet and transit book | DMS versions, records, retention, legal hold |
| Status chasing | Phone and physical follow-up | In-app queues, notifications, and audit trail |
| Support | Informal ICT desk | `/helpdesk` tickets and Tier-1 rota |

## 4. Governance

| Body | Role in change |
|------|----------------|
| Project Steering Committee (ED ICT sponsor, MD Office representative, division directors) | Mandate, go / no-go, unresolved resistance |
| Project Manager | Wave schedule, change-control log, BOQ tracking |
| Change Manager | Plan, communications, adoption reporting |
| Change Management Officer (NPA) | Internal authority, circulars, champion discipline |
| Division champions (one per division) | Local readiness, training attendance, first-line coaching |
| Registry leads | SOP sign-off and parallel-run quality |
| Port IT leads | Site readiness and local escalation |
| Helpdesk lead | Hypercare ticket pattern reporting |
| ICT lead | SSO, VPN, workstations, environment parity |

Weekly progress meetings, monthly steering reviews, and quarterly milestone sign-offs remain as in the proposal.

## 5. Phased approach

Aligned with `docs/rollout/NATIONAL_ROLLOUT_RUNBOOK.md`.

### Phase A — HQ go-live

| Step | Change action | Evidence |
|------|---------------|----------|
| A1 | Steering committee issues the executive mandate, Why first | Signed circular |
| A2 | Confirm division champions and registry leads | Completed register |
| A3 | Brief executives on dashboard, approval, and seal | Track A attendance |
| A4 | Train registry and officers; complete foundation assessments | 80% checklist |
| A5 | Pilot My Work, correspondence register, and records with two divisions | Pilot notes |
| A6 | Parallel run where registry requires it; then HQ cutover | Registry SOP sign-off |
| A7 | Hypercare: daily stand-up for 30 days | Helpdesk log |

### Phase B — Pilot ports (Apapa, Rivers, Tin Can)

| Step | Change action | Evidence |
|------|---------------|----------|
| B1 | Port sensitisation: why the port cannot wait on a travelling file | Attendance list |
| B2 | Train-the-trainer: two registry leads per port | Trainer sign-off |
| B3 | Parallel run: legacy log + ECM register | Sample QA |
| B4 | Cutover sign-off and port hypercare | Exit checklist |

### Phase C — National ports wave

- Waves of 4–6 ports.
- Each port repeats B1–B4 with the local champion and registry desk checklist.
- Monthly deployment newsletter reports wave status.

## 6. Stakeholder impact

| Group | What changes for them | Support |
|-------|------------------------|---------|
| MD / EDs / Directors | Approve and seal in ECM; acting cover still applies | Track A briefing |
| Divisional / departmental officers | Inbox, minutes, drafts, and sent items replace file chase | Track B workshop |
| Registry and secretariat | Capture, register, dispatch, physical custody | Track C practical |
| Port officers | Same workflows over VPN | Train-the-trainer + local SOP |
| ICT administrators | Users, roles, backup, integrations | Track D workshop |
| Records / audit / legal | Retention, legal hold, compliance export | Module 3 briefing |
| Casual / infrequent users | Login, inbox, helpdesk | Module 1 + quick card |

## 7. Success measures

Use the rollout exit criteria, plus adoption signals:

- 95% of registry staff at the location completed foundation training
- Inbox / Sent SLA within the agreed threshold for two weeks
- Helpdesk backlog under 10 open tickets after week 4
- Legacy priority batch imported with QA sample sign-off
- No open high-impact resistance items on the adoption log at cutover
- Division champion confirms officers are using ECM as the system of record

## 8. Risks this plan treats

| Risk | Source | Change response |
|------|--------|-----------------|
| Staff resistance / low adoption | Proposal R3 | Executive mandate, champions, role-based training |
| Scope creep | Proposal R5 | Change control board; fixed ₦350M cap |
| Parallel-run drift | Rollout runbook | Registry QA sample before cutover |
| Port connectivity | Proposal R2 | Do not cut over a port that fails the site survey |

## 9. Decision log

| ID | Decision | Date | Owner | Status |
|----|----------|------|-------|--------|
| CM-D01 | ECM is the system of record after location cutover | | Steering committee | Open |
| CM-D02 | Paper register may continue only during the agreed parallel-run window | | Registry lead | Open |
| CM-D03 | Go-live requires champion, trainer, and helpdesk cover named | | Change Manager | Open |

## 10. Related documents

- `docs/change-management/STAKEHOLDER_AND_CHAMPION_REGISTER.md`
- `docs/change-management/COMMUNICATIONS_PLAN.md`
- `docs/change-management/ADOPTION_AND_RESISTANCE_LOG.md`
- `docs/change-management/CHANGE_CONTROL_REQUEST.md`
- `docs/rollout/NATIONAL_ROLLOUT_RUNBOOK.md`
- `docs/rollout/TRAINING_CURRICULUM.md`
- `docs/rollout/HELPDESK_OPERATIONS.md`
