# P2-F: Managing uncertainty, decision requests and interaction

**Planned, not implemented.** It follows the [comparison of candidates in P2-E](P2.md#p2-e-compatibility-of-several-assets-and-scoring-plans) and gives P2-G resolved requirements, open questions, the basis of decisions and the place to resume. The core, MCP, a future workbench and batch processing share one set of decision rules. Protocol interaction is an optional ability.

## When a person has to answer

First judge whether missing information would change the result. Technical facts are looked up by the system, preferences are expressed by the user, and permission to access and operate is checked separately. Questions that existing evidence can answer come first. With several doubts, ask first about the one that rules out the most infeasible plans and affects rework the most. Only steps that depend on the answer pause.

| Situation | Decision and explanation |
|---|---|
| Clearly stated: "at most 30,000 triangles after export, with clothes and hair" | It is a hard limit with that way of counting. Without export evidence it is to be verified. Viewport faces cannot stand in, and the user is not asked again about high or low poly |
| The project has one character budget, and an ordinary NPC is added | Filled in from the project budget and evidence of similar scenes, with source, scope and how to choose otherwise |
| An empty project gets an editable prototype of a knight | Without hard conflicts and with cheap rework, use Balanced, state the assumptions, and do not ask about the number of faces |
| The use of a main character for final release is undecided, and mobile and film plans differ a lot | Ask "Where will this character mainly be used?" with options such as mobile game, PC game, animation render, static display and not decided yet. Not decided yet can lead to an editable draft, while the final delivery is still to be confirmed |
| File permission or evidence for the armature is missing, or all plans violate hard conditions | Return waiting for permission, to be verified or blocked. Choosing a level of quality cannot remove these limits |

Rules, context, authorized preferences and default strategies may resolve low-risk matters in the [order of P2-C](P2.md#p2-c-production-profile-and-default-parameters). An LLM may interpret intent, suggest aesthetic directions and pass on answers. Matters the user has to decide in person must not be completed by a suggested value, a model's guess or a timeout.

## Decision requests and responses

This is a draft of the domain contract of the core. Field names do not fix a transport format or database structure.

| Fields of a Decision Request | Content |
|---|---|
| Identity and scope | Contract version, task ID, request ID, plan revision, scope of project and user, related context snapshot, time asked and validity |
| What is open | Target entity, requirement field, reason for the gap or conflict, references to evidence, affected candidates and steps, risk, cost of rework and reversibility |
| Question and limits of the answer | Question for the user, stable IDs and explanations of options, allowed type, unit, range, required fields, and whether a custom value or being undecided is allowed |
| Decision rules | Suggested value and its basis, who may decide, whether it has to be confirmed in person, usable default strategies, and feasible alternatives after declining. A suggested value is not a chosen value |

| Fields of a Decision Response | Content |
|---|---|
| Linking and protection against repeats | Contract version, task ID, request ID, revision, response ID and time. The scope is checked by a trusted host |
| Result | Answered, declined or cancelled. Only answered carries a choice or a custom value with unit. Timeouts, disconnects and protocol errors are recorded as transport events by the adapter |
| Source and basis | Kind of decider, channel, reference to the original intent or the user's answer, strategy version and references to evidence. Automatic and human decisions can be queried separately |

Scope, state of the request, version, validity, type of answer, options, unit and limits are validated. Invalid input returns a reason that can be corrected and keeps the request open. An answer cannot directly name commands to run or bypass hard conditions. Ordinary preferences may be passed on by the client. When confirmation in person is needed, use a basis that can be verified, not just a model claiming that the user agreed. If the channel cannot be verified, it stays to be confirmed.

## Interaction and structured fallback

1. **Core decision.** Create the open matter and first try to resolve it automatically. Filling in automatically also creates a decision record. When human input is needed, save a checkpoint before handing the request to an entry point.
2. **Negotiating abilities.** The MCP adapter checks the available modes by the protocol version negotiated for the connection and what the client declares, and checks again after reconnecting. A native form is only used when the current request context allows it, the client supports forms and the question can be expressed without loss. The client's name alone cannot decide.
3. **Native elicitation.** Following the [MCP Elicitation specification](https://modelcontextprotocol.io/specification/2025-11-25/client/elicitation), map the question and limits of input to a form that the client displays. accept carries content into validation by the core, decline means refusing to answer, and cancel means cancelling this interaction. Only ask for creative parameters that are not sensitive, and never for passwords, tokens or private file content. The first version does not depend on URL mode.
4. **Structured fallback.** Without forms, without a valid request context or when a form cannot express the question, end the current tool call and return needs_clarification, task and request ID, plan revision, question, options, range, basis of the suggestion, what is blocked and how to resume. The client can pass it on in natural language and make a new call with the answer. Without a reply, open requests can be queried, and it is not assumed that the LLM will pass them on. If a question was shown and the result is unclear, check the state first, and do not show a dialog and ask a second time at once.
5. **Other entry points.** Workbench and add-ons can show the same request. Batch processing only handles items that may be resolved automatically and puts the rest in a queue. No entry point may use another channel to get around a refusal or to ask for the answer again.

For example, a native form and a fallback in conversation can both yield the answer "mobile game". The core maps it to Mobile, keeps the user's black hair, white dress and slow walk, and recalculates budget and candidates. Choosing a use does not also approve downloading characters or changing the project.

## Task recovery and decision history

- **Checkpoint.** Stores who the task belongs to, plan revision, references to intent and context, resolved items, candidate versions, blocked steps, open requests and where to resume. A checkpoint is independent of one MCP call and the stdio process. Storage is offered through a port of the core, keeps only what is needed, and does not store full conversations by default. How it is really persisted and migrated is left to the implementation review.
- **Accepting and resuming.** Check identity, request, context, authorization and dependencies again. On condition of the original revision, record the answer, close the request and advance the revision in one go. A repeated response returns the existing result without advancing again. A conflicting answer must not overwrite an earlier decision. After an interruption and restart, continue from the last consistent checkpoint and only recalculate affected steps.
- **Declining and cancelling.** Giving a reason for declining is optional, and paths that do not depend on the item may continue. Cancelling a question keeps the place where it paused. Only clearly cancelling the whole task ends it and closes its open requests. After declining or cancelling, the question is not asked again through another channel.
- **Timeouts and invalidation.** A timeout, disconnect or restarted service is not an answer. A request that is still valid can be resumed by its ID. When it expires or the intent, project or dependencies concerned change, the old request becomes invalid, differences are shown and a new request is created if needed. A late answer cannot be written to a new version. Unrelated changes keep the original decision.
- **History and handover.** Record value before and after, source, channel, rule, evidence, time and reason for invalidation. When the user chooses otherwise, a new revision is created and the old basis is kept. P2-G lists open items and blocked steps. Resuming planning triggers no download, scene write or publication.

## Dedicated acceptance

[Q16 to Q18](P2.md#acceptance-matrix) still cover the user experience. F01 to F10 below are additional, with 0 of 10 done. Each fixes input, client abilities, context version and expected state, and checks decision history and side effects.

| ID | Scenario | Pass condition |
|---|---|---|
| F01 | The core without MCP SDK and without an interface | Project default and Balanced each create an automatic record that can be explained. An explicit limit of 30,000 triangles is not overridden |
| F02 | A session that supports native forms | The question about use is only shown once. After accepting mobile game, the option is validated, and planning resumes with Mobile and the original requirements |
| F03 | Elicitation is not declared, only URL mode exists, or a form cannot express it | A complete structured question is returned and the current call ends. A new call brings the same answer, with the same completion and ranking as F02 |
| F04 | Abilities change after a reconnect, or the connection drops after sending a native request | Negotiate again, keep only one valid open item, do not ask twice and do not accept automatically |
| F05 | Values out of range, invalid units, unknown options, responses across tasks or users | Wrong input is refused and the plan does not change. Across scopes, no details of other tasks are returned |
| F06 | Clearly declining, cancelling the question, cancelling the whole task | The three states can be told apart without asking again through the fallback. The first two keep independent work, and an ended task refuses late answers |
| F07 | Timeout, process restart, interrupted checkpoint write | Resume from a consistent version. What was not answered is still open, committed decisions are not lost, and nothing advances twice |
| F08 | The same response replayed, and two entry points submitting opposite answers at once | A revision accepts at most one. Repeats are idempotent, conflicts can be queried, and nothing is overwritten silently |
| F09 | Expired answer, switched project, new dependency version and the user choosing otherwise | Invalid answers are refused with the differences listed. Only related steps are recalculated, and history and unrelated decisions are kept |
| F10 | Batch processing without human confirmation, or an LLM filling in the suggested value itself | What has to be confirmed in person is still open. Choosing a use gives no permission to download, modify files or publish |

When P2-G repeats everything, client versions, negotiated abilities, real channel and final decision of Codex and Claude Code are recorded. A controllable test client also covers both the native path and the fallback. Entry points that were not tested are listed separately, and simulated results cannot replace records with real clients.
