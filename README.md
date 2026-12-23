# Finite State Model for Codex

**[▶ Open the interactive demo](https://exec77.github.io/finite-state-model/demo/#overview)**

[Русский](README.ru.md) · [Download ZIP](https://github.com/exec77/finite-state-model/archive/refs/heads/main.zip) · [Example report](demo/report.md)

**Can a workflow run forever even when every loop has an exit?** A photo processor may retry indefinitely while waiting for a signal. A successful trace shows that delivery is possible. It takes a separate check to establish that every permitted path reaches the recipient.

This Codex skill traces executable code to reconstruct an explicit state graph with source references. It checks event coverage, conflicting rules, missing handoffs, safety assertions and progress. It also generates a standalone interactive diagram. The bundled interface, skill instructions and reports are in Russian.

You can also [compare audit coverage across runs](#compare-audit-coverage-across-runs) and see when a previously checked branch disappears, even if the graph still gives the same answer.

The [print shop example](#check-recovery-evidence-together-with-the-refinement-tree) shows how a graph can still guarantee delivery after the evidence for a handoff has disappeared.

[![A review finding sends the result back for revision](demo/map.svg)](https://exec77.github.io/finite-state-model/demo/#remark)

## Five scenarios with Play

1. [Before the fix](https://exec77.github.io/finite-state-model/demo/#overview). The source recovers, but the process rereads the same empty response three times. The request count stays at one. Playback stops while the loop could continue forever.
2. [After the fix](https://exec77.github.io/finite-state-model/demo/#recovery). A new request returns a usable response. Two parallel tasks prepare a file and its description for delivery.
3. [Review finding](https://exec77.github.io/finite-state-model/demo/#remark). Press **Play**. Initially every review ends in acceptance. Then a single rule returns to the model. A legitimate finding sends the result back for revision. Delivery remains possible from all four states but is inevitable from only two, since revisions can repeat indefinitely. These counts describe graph states, not success probabilities.
4. [Top-down refinement](https://exec77.github.io/finite-state-model/demo/#refinement). Play expands a photo delivery into individual actions. It then starts at confirmed delivery and works backwards. The brightness check only turns green once both paths are covered. Each number is the maximum remaining transition count under the example’s assumptions.
5. [Hidden handoff gap](https://exec77.github.io/finite-state-model/demo/#gap). Play splits a file transfer into a status write and the actual send. A crash between them leaves a file marked as sent. On restart the service skips it. The original graph guarantees delivery from all three states. The refined graph guarantees it from only two of five, excluding the entry.

Hover, focus or tap a step for details. Use ⛶ to keep the overview fixed. For offline use, open `demo/index.html` from the extracted archive.

## Does every state with pending work lead to success?

**How one missing transition changes the conclusion.** A music sequencer can resume after a rest or delay playback again. In the full graph, success is possible from every state (**CAN 3/3**) and inevitable from only one (**MUST 1/3**). Removing the repeated delay makes the graph report **MUST 3/3**. The independent inventory preserves that branch and identifies where it disappeared during refinement.

### Check the model against independent evidence

1. Before modeling, identify the required deliverables, recipient and evidence of acceptance. Trace inputs, writes, wake-up triggers and outcomes in the source. Freeze the inventory with `scripts/convergence.py` and put the resulting identifier in the model’s `controls_id`.
2. Pass the inventory with `--controls`. The builder checks transitions in both directions, boundaries at every level of refinement, permissions, outstanding obligations and acceptance of all parts from the same version. If the goal is ambiguous, compare alternative interpretations on the same transitions.
3. Check `audit_status` and `independent_controls.findings` in `analysis.json`. Compare states outside MUST and paths to a cycle, dead end or legitimate stop in `convergence.strict` and `convergence.conditional`. The conditional calculation retains the consequences of earlier failures.

| Status | Meaning |
|---|---|
| `checked_scope` | The declared scope passed the checks. Inevitable success is a separate result. |
| `incomplete` | Evidence is missing or checks found gaps. The builder writes a report and exits with code 2. |
| `graph_only` | The caller explicitly selected `--graph-only` for an intermediate calculation. |

[Independent checks](references/convergence.md) also support code without transition tables. The analyst supplies branches and source ranges, as in the JavaScript parcel sorter example. For literal Python dictionaries the skill extracts transitions and triggers without executing the project. The analyst still verifies source coverage and the meaning of each condition.

Run this example from the repository root. The final command intentionally exits with code 2. Compare `$T/full/report.md` and `$T/deep/report.md`.

```sh
T=$(mktemp -d)
python3 -I scripts/check_convergence.py --examples "$T/input"
python3 -I scripts/convergence.py "$T/input/controls.plan" "$T/input" "$T/frozen.json"
python3 -I scripts/build.py "$T/input/full.model" "$T/input" "$T/full" --controls "$T/frozen.json"
python3 -I scripts/build.py "$T/input/deep.model" "$T/input" "$T/deep" --controls "$T/frozen.json"
```

## What happens after a failed handoff?

Imagine a service saves a reply with an empty attachment. The sender records success, but the recipient cannot use the file. Every retry reads the same saved reply. Even after the source recovers, nobody requests a fresh copy.

The skill asks Codex to check three things in the executable code.

1. **Acceptance.** Compare what the sender calls success with what the recipient can use. Keep useful partial results and identify who owns each remaining task.
2. **Recovery.** Trace the same failure twice, then let the cause disappear. Who notices, starts a new attempt and applies the result after a restart or missed notification? If an external effect is uncertain, check how the system reconciles it or prevents duplicates before retrying.
3. **Evidence.** Trace code branches to the graph and graph edges back to the code. Include real failure loops in the main graph. For each gap, report the shortest reproducible path, what stayed unchanged, who missed the handoff, the source location, a proposed fix and how to verify it.

Two failures can expose a bug. A guarantee for any finite number of failures needs a separate argument about recovery and scheduling. The [audit guide](references/audit.md) explains how to distinguish those assumptions from graph results.

> $finite-state-model Show what happens if the same handoff fails twice and the source recovers before the next check. Trace the work to the recipient and show any remaining gap.

## From a goal to individual actions and back

A single “send” step can hide four distinct events. The system records an intent, sends a request, produces an external effect and saves a receipt. A crash after the first event can leave work unsent. A crash after the third can make a retry duplicate the effect.

**Top down.** Start with one authorized request and an outcome the recipient can verify. Split each step wherever an interruption changes the next valid action. Use the optional [refinement tree](assets/refinement.json) to record expected entries, exits, effects and unresolved cases.

**Bottom up.** The analyzer checks child outcomes against the graph and keeps internal loops. For each group it separates states where delivery is inevitable (MUST), possible but avoidable (CAN minus MUST), or unreachable. A missing child or an unexpected effect blocks the conclusion at the parent. The report includes a shortest counterexample when a graph guarantee fails.

In the [worked example](references/refinement.md), all seven states guarantee delivery on the graph. The effect of stopping the worker is outside the example, so the end-to-end guarantee remains open. Existing models without a tree still run the graph checks.

## What happens after the last failure?

Suppose an acknowledgement gets lost. Every new message now arrives. Who notices the unfinished work and recovers the missing acknowledgement?

**Strict analysis** keeps all permitted transitions, including loops with exits. **Conditional analysis** checks what happens next from every previously reachable state. Even when future losses are ruled out, outstanding obligations and unknown outcomes remain in the model.

- **Sensitivity to assumptions.** Give a reason and a risk for each excluded transition. The analyzer restores individual transitions and, when tagged with `class`, whole groups of transitions and reports which states gain or lose guaranteed delivery. This can reveal that a filter removed a legitimate review finding along with invalid responses.
- **Completeness and version consistency.** When the model declares the required parts and their versions, incomplete or mixed-version packages cannot count as delivery.
- **Process levels.** The report distinguishes user milestones, actions, technical states and combinations of related state machines. Extra verification states do not increase the milestone count.

The [sample report](demo/report.md) assesses safety, transition closure, reachability and inevitable delivery separately for each scenario. Checking whether the model matches the implementation requires tracing code branches through actual acceptance. The [model guide](references/model.md) covers conditional analysis and version checks.

## How to find a missing transition

Suppose the first review closes item A. The next review closes B but reopens A. Subtracting B from the previous list of outstanding items loses A. The recipient may get an empty assignment or accept an incomplete result.

- **Code coverage.** Before drawing the graph, the agent inventories entry points and branches independently. The builder checks the supplied links between outcomes and edges in both directions. If a trace misses both sides of a branch, the inventory records one point with two missing outcomes. A trace gap alone does not establish a defect.
- **Successive decisions.** Given the recorded decisions, the builder recomputes outstanding items and flags empty assignments and contradictions, such as withdrawing an item while also requiring it to be fixed.
- **Delivery and background work.** A recipient may have access while the system is still waiting for a receipt. The analyzer evaluates these guarantees separately. A redirect or a simulated recipient alone cannot establish actual access.
- **State rank.** For states with inevitable delivery, the rank gives the maximum number of transitions to first delivery. The goal has rank zero. Ranks are recalculated after excluding future failures.

### Who picks up the work after a restart?

A parcel is marked as sent just before the carrier receives it. If the service stops in between, a worker that selects only queued parcels will skip this one. The [boundary checks](references/boundaries.md) let you test that gap using the record the next worker actually reads.

- **External effects.** Check interruptions before sending, after sending, after the effect and after saving the receipt. An unknown outcome calls for reconciliation or evidence that repeating the action is safe.
- **Recovery filters.** Compare the saved record with each supplied filter and follow matching routes to a new assignment and acceptance. The report separates a known rejection from a missing condition.
- **Merged decisions.** Follow the same item ID through early feedback, prior groups and withdrawals. Compare the remaining requirements with the assignment the recipient received.
- **Repeated reviews.** Rotating a parcel can fix its length and violate its width, then bring the original problem back. The analyzer flags reopened obligations in graph cycles. With concrete responses and a proposed measure, it checks whether the measure decreases along the supplied path.

The optional `boundaries` field keeps these findings separate from graph guarantees. `compare.py` shows new and resolved findings even if the graph is unchanged. The agent still has to verify that the filters cover the code and that the responses can actually occur.

### Draft an inventory and compare models

From the package root, generate a draft for the bundled example without running the analyzed file.

```bash
python3 -I scripts/inventory.py assets example.py > inventory.json
```

The command parses only the Python files you list. Review the scope, record observed outcomes, evidence and links to edges, then put the array in the corresponding model’s `inventory` field. Other languages can use the same [inventory format](references/model.md). The agent checks the meaning of conditions and traces actual acceptance in the code.

To follow candidate local imports under the source root, run `python3 -I scripts/inventory.py --dependencies assets example.py > scope.json`. This produces an object with files, imports, calls, assignments and exception handlers. Review the `inventory` array before adding it to the model. Dynamic registration and consumers outside the import chain require a separate search.

In `super().__init__()`, both calls start at the same position. The scanner uses end positions and, if needed, the path through the syntax tree to distinguish them. Existing unique keys stay valid. Review ambiguous links individually. The tree shows whether a loop belongs to an `if` block. Execution still needs separate evidence.

Build the original and expanded models in separate directories. Keep model titles and the IDs of unchanged states and edges stable.

```bash
python3 -I scripts/compare.py old/analysis.json new/analysis.json
```

The comparison identifies added states and edges, paths to states that can no longer reach delivery, and states that lost the guarantee of delivery.

Even with identical states and edges, compare the new and resolved findings in both the strict and conditional analyses. For example, a user can receive a file while cleanup may now run forever. Check `lost_drained` for affected states and `conditional_lost_drained` for the same change under stated assumptions. If assumptions changed, review them before attributing the difference to code.

The rank calculation counts each distinct successor once after exclusions. A state gets its rank once all its eligible successors have ranks and at least one exists. Parallel edges add no extra work to the queue. A possible self-loop still prevents guaranteed delivery from a non-goal state, even with an exit.

### Check coverage before calculating delivery guarantees

A graph can be internally consistent even if it omits an entire recovery route. Save the original scan before selecting paths. The `--dependencies` option drafts an `audit_plan` for Python exception handlers. Extend it independently with the operations, variants, filters, decision sources and deliverables you expect to review. Then compare the plan and the annotated model against the original scan.

```bash
T=$(mktemp -d)
python3 -I scripts/inventory.py --dependencies assets library.py > "$T/scope.json"
python3 -I scripts/check_preflight.py --examples "$T/input"
python3 -I scripts/preflight.py "$T/input/error-after.json" --scan "$T/scope.json" > "$T/coverage.json"
cat "$T/coverage.json"
```

The sample model focuses on two exception handlers. The full scan also lists other code points. Those unmatched keys illustrate a difference in scope and require review before drawing conclusions about defects.

Read `gaps` in each result. A missing match needs investigation. A clean list only covers the declared scope. The [preflight guide](references/preflight.md) explains how to document exclusions and run these checks.

- **History and ordering.** Replay writes, counter increments and indexed reads with complete and incomplete records. Detecting a recurring problem still leaves open whether the review process will terminate.
- **Merged decisions.** Test whether an older group can bring back a withdrawn item even when there was no early feedback.
- **Content at delivery.** Compare the intended action with the one each artifact actually describes, including paths that bypass correction. In the [library example](assets/library.py), an instruction can say “return” instead of “collect” despite matching IDs and versions.
- **Repeated failures.** Check each release variant after recovery options run out. When permission and availability return, trace whether an identical failure blocks a fresh request and who still owns the correction.

### Follow a warning through to the next assignment

An interrupted job has already started, so the intake worker skips it. The review worker only accepts completed jobs. Both workers are running, yet neither picks up the record. The [dispatch example](assets/dispatch.py) shows how adding a recovery filter changes the outcome.

Pass the same `--scan` arguments to `preflight.py` and `build.py`. You can combine scans from several source roots. The Python scanner suggests readers of fields written in exception handlers. The agent checks that those readers actually see the saved record.

With a plan or an external scan, the builder writes `followup.json`. It links each reviewed warning to the saved fields, reasons for rejection, owner, wake-up source and evidence of a new assignment. It keeps open questions and justified exclusions separate. A matching field name alone cannot establish a handoff.

```bash
T=$(mktemp -d)
python3 -I scripts/check_followup.py --examples "$T/input"
for v in before after; do
  python3 -I scripts/build.py "$T/input/$v.json" assets "$T/$v" --scan "$T/input/scope.json" --graph-only
done
python3 -I scripts/compare.py "$T/before/analysis.json" "$T/after/analysis.json"
```

Check `followup_changes` for the two records that move from `blocked` to `traced`. The [follow-up guide](references/followup.md) also explains how to distinguish a pending receipt from a final refusal, preserve existing obligations after temporary failures stop, and check background cleanup without another request.

### Compare audit coverage across runs

An audit can miss a branch while the graph still has exactly the same states, edges and delivery guarantees. In this example, the second audit drops the recovery path for a job that has already started. The job still appears in the graph.

```bash
T=$(mktemp -d)
python3 -I scripts/check_followup.py --examples "$T/input"
for v in sample omitted; do
  python3 -I scripts/preflight.py "$T/input/$v.json" --root assets --scan "$T/input/scope.json" > "$T/$v-plan.json"
  python3 -I scripts/build.py "$T/input/$v.json" assets "$T/$v" --scan "$T/input/scope.json" --graph-only
done
python3 -I scripts/compare.py "$T/sample/analysis.json" "$T/omitted/analysis.json"
```

Look for `removed_variants` and `removed_routes`. Both identify the missing case, `started`. The two graphs agree on where delivery is possible (CAN) and where it is inevitable (MUST). The comparison tells you which evidence to revisit.

- **Check each route independently.** Define examples in `required_cases[].samples` before annotating the graph. The [variant checker](scripts/variants.py) compares the event order, saved fields, failure sequence and expected handoff. Optional file hashes tie configuration checks to a source snapshot.
- **Find work left without an assignee.** In `followup.json`, start with `limits` and `unlinked_conditions`. Check the same saved record against every recovery filter. Verify who wakes up after a restart and who actually accepts the work.
- **Test different event orders.** A late receipt after one request times out and a second reader replacing a pending marker require separate examples. For a recurring review finding, show a repeatable cycle across fresh versions or justify why the work must decrease.

A matching example confirms only the annotated route. The analyst still needs to verify that the code can take it and that all relevant alternatives are covered.

### Check recovery evidence together with the refinement tree

Use `--baseline` for requirements and saved records gathered separately from the graph, `--scan` for the source inventory and `--previous` for a prior analysis. The [joint check](references/assurance.md) reports lost paths and gaps in coverage before the graph results. It distinguishes a complete earlier edition from mixed versions visible during an update.

The [print shop controls](scripts/check_joint.py) exercise all three inputs. They include an incorrect record repeated in the annotations, a missing recipient acknowledgement and an update in both orders. Matching a sample alone cannot prove that the implementation takes that path.

Run this example from the repository root. Each model includes a refinement tree. The first run establishes the reference handoff. The next five reuse the same source inventory and requirements.

```bash
T=$(mktemp -d)
I="$T/input"
python3 -I scripts/check_joint.py --examples "$I"
python3 -I scripts/build.py "$I/good.json" assets "$T/good" --baseline "$I/basis.json" --scan "$I/scope.json" --graph-only
for v in wrong omitted extra cut claims; do
  python3 -I scripts/build.py "$I/$v.json" assets "$T/$v" --baseline "$I/basis.json" --scan "$I/scope.json" --previous "$T/good/analysis.json" --graph-only
done
python3 -I scripts/compare.py "$T/good/analysis.json" "$T/omitted/analysis.json"
```

| Case | What to look for |
|---|---|
| `good` | After a timeout, the editor accepts the saved job. The handoff is `traced`. |
| `wrong` | Three annotations omit a field that contains an empty slot. The sample still matches, but the independent check returns `unverified`. |
| `omitted` | The model is renamed and the route annotation disappears. The graph still gives the same CAN and MUST results. The comparison lists `resume` under `lost_evidence`. |
| `extra` | An unsupported requirement makes delivery look impossible. The original requirements still give CAN and MUST for all four states. |
| `cut` | Filtering removes the only recovery step. Restoring it raises the number of states with guaranteed delivery from two to four. |
| `claims` | The proof and index both show the wrong title under a valid evidence ID. Each output gets its own finding. |

Read `report.md` for the conclusions and `analysis.json` for the exact paths. The example deliberately leaves some source points unmapped, so even the successful handoff leaves overall coverage open. The [guide](references/assurance.md) also tests both orders of a partial update, tracking target, active and visible versions for each part.

### Run the sensitivity checks

From the package root, run these checks with Python 3.9 or later.

```bash
python3 -I scripts/check_sensitivity.py
python3 -I scripts/check_refinement.py
python3 -I scripts/check_boundaries.py
python3 -I scripts/check_preflight.py
python3 -I scripts/check_followup.py
python3 -I scripts/check_joint.py
python3 -I scripts/check_convergence.py
```

These offline checks cover delivery, missed assignments, stale responses, refinement and recovery. The [parcel example](assets/locker.py) includes faulty and working variants. Follow the [reproduction steps](references/boundaries.md) to build all six models and compare each pair.

## Install

To generate new maps, use Python 3.9+ and Graphviz with `dot` on PATH. Node.js with a resolvable `@viz-js/viz` also works. From the extracted directory run:

```bash
bash install.sh
```

The installer creates `finite-state-model` under `$CODEX_HOME/skills` or `~/.codex/skills` and refuses to overwrite an existing installation. Pass a different parent skills directory as the first argument if needed. Without Bash, copy SKILL.md, LICENSE and the agents, assets, references and scripts directories into a folder named finite-state-model under your skills directory.

Open a new Codex conversation in your project and ask:

> $finite-state-model Trace the order workflow from payment to customer access. Check duplicate notifications, a crash after payment and a lost queue message. Show counterexamples and build an interactive map. Keep the project read-only.

## Reproduce the sample

Run from the package root with a fresh output directory:

```bash
python3 -I scripts/build.py assets/example.json assets output --graph-only
```

The [sample code](assets/example.py) and [input model](assets/example.json) describe a small photo workflow. All seven reachable states guarantee delivery under the sample assumptions. The builder reads referenced source files without executing them.

| Output | Contents |
| --- | --- |
| index.html, map-1.svg | Interactive map and vector diagram |
| model.json, transitions.tsv | State graph, transitions and source locations |
| report.md, analysis.json | Findings, witnesses, graph sets and file hashes |

## Interpret the results

Codex reads the project and builds the [model](references/model.md). The analyzer evaluates the declared finite cases. It computes reachability, then separately checks whether every possible continuation leads to delivery. A legitimate stop without delivery counts separately. Missing events, unverifiable guards and unmodeled dependencies limit what can be inferred about the running system. Use the [audit checklist](references/audit.md) to review those assumptions and inspect generated artifacts for private project details before sharing.

[MIT license](LICENSE)
