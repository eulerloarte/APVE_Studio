---------------------------- MODULE APVEWorkflow ----------------------------
EXTENDS Naturals, FiniteSets, TLC

CONSTANTS MaxExecution, MaxAttempts
ASSUME /\ MaxExecution \in Nat \ {0}
       /\ MaxAttempts \in Nat \ {0}

Versions == 1..MaxExecution
Attempts == 1..MaxAttempts
Stages == {"render", "quality"}
ActivePhases == {"RENDERING", "VALIDATING"}
Phases == ActivePhases \cup {"COMPILING", "FAILED", "CANCELLED", "COMPLETED"}
Jobs == [execution : Versions, stage : Stages, attempt : Attempts]
NoJob == [execution |-> 0, stage |-> "none", attempt |-> 0]

VARIABLES phase, execution, attempt, active, outbox, commands, leased,
          results, inbox, counts, dsl, artifact, published, cancelled

vars == <<phase, execution, attempt, active, outbox, commands, leased,
          results, inbox, counts, dsl, artifact, published, cancelled>>

Job(stage, number) == [execution |-> execution, stage |-> stage, attempt |-> number]
Stage == IF phase = "RENDERING" THEN "render" ELSE "quality"

Init ==
    /\ phase = "COMPILING"
    /\ execution = 1
    /\ attempt = 1
    /\ active = NoJob
    /\ outbox = {}
    /\ commands = {}
    /\ leased = {}
    /\ results = {}
    /\ inbox = {}
    /\ counts = [key \in Versions \X Stages |-> 0]
    /\ dsl = 0
    /\ artifact = 0
    /\ published = 0
    /\ cancelled = {}

Compile ==
    /\ phase = "COMPILING"
    /\ phase' = "RENDERING"
    /\ dsl' = execution
    /\ outbox' = outbox \cup {Job("render", 1)}
    /\ UNCHANGED <<execution, attempt, active, commands, leased, results,
                   inbox, counts, artifact, published, cancelled>>

Publish(job) ==
    /\ job \in outbox \ commands
    /\ commands' = commands \cup {job}
    /\ UNCHANGED <<phase, execution, attempt, active, outbox, leased, results,
                   inbox, counts, dsl, artifact, published, cancelled>>

ConfirmPublish(job) ==
    /\ job \in outbox \cap commands
    /\ outbox' = outbox \ {job}
    /\ UNCHANGED <<phase, execution, attempt, active, commands, leased, results,
                   inbox, counts, dsl, artifact, published, cancelled>>

Acquire(job) ==
    /\ phase \in ActivePhases
    /\ active = NoJob
    /\ job = Job(Stage, attempt)
    /\ job \in commands \ leased
    /\ leased' = leased \cup {job}
    /\ active' = job
    /\ UNCHANGED <<phase, execution, attempt, outbox, commands, results,
                   inbox, counts, dsl, artifact, published, cancelled>>

Expire ==
    /\ phase \in ActivePhases
    /\ active # NoJob
    /\ active' = NoJob
    /\ IF attempt < MaxAttempts
       THEN /\ attempt' = attempt + 1
            /\ phase' = phase
            /\ outbox' = {Job(Stage, attempt')}
       ELSE /\ phase' = "FAILED"
            /\ outbox' = {}
            /\ UNCHANGED attempt
    /\ UNCHANGED <<execution, commands, leased, results, inbox, counts,
                   dsl, artifact, published, cancelled>>

Finish(job) ==
    /\ job \in leased \ results
    /\ results' = results \cup {job}
    /\ UNCHANGED <<phase, execution, attempt, active, outbox, commands,
                   leased, inbox, counts, dsl, artifact, published, cancelled>>

Receive(job) ==
    /\ phase \in ActivePhases
    /\ job = active
    /\ job = Job(Stage, attempt)
    /\ job \in results \ inbox
    /\ inbox' = inbox \cup {job}
    /\ counts' = [counts EXCEPT ![<<execution, Stage>>] = @ + 1]
    /\ active' = NoJob
    /\ attempt' = 1
    /\ IF phase = "RENDERING"
       THEN /\ phase' = "VALIDATING"
            /\ artifact' = execution
            /\ outbox' = {Job("quality", 1)}
            /\ UNCHANGED published
       ELSE /\ phase' = "COMPLETED"
            /\ published' = execution
            /\ outbox' = {}
            /\ UNCHANGED artifact
    /\ UNCHANGED <<execution, commands, leased, results, dsl, cancelled>>

Cancel ==
    /\ phase \notin {"COMPLETED", "CANCELLED"}
    /\ phase' = "CANCELLED"
    /\ cancelled' = cancelled \cup {execution}
    /\ active' = NoJob
    /\ outbox' = {}
    /\ UNCHANGED <<execution, attempt, commands, leased, results,
                   inbox, counts, dsl, artifact, published>>

Revise ==
    /\ phase = "FAILED"
    /\ execution < MaxExecution
    /\ execution' = execution + 1
    /\ phase' = "COMPILING"
    /\ attempt' = 1
    /\ dsl' = 0
    /\ artifact' = 0
    /\ UNCHANGED <<active, outbox, commands, leased, results, inbox,
                   counts, published, cancelled>>

Next ==
    \/ Compile
    \/ Expire
    \/ Cancel
    \/ Revise
    \/ \E job \in outbox \ commands : Publish(job)
    \/ \E job \in outbox \cap commands : ConfirmPublish(job)
    \/ Acquire(Job(Stage, attempt))
    \/ \E job \in leased \ results : Finish(job)
    \/ Receive(active)

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ phase \in Phases
    /\ execution \in Versions
    /\ attempt \in Attempts
    /\ active \in Jobs \cup {NoJob}
    /\ {outbox, commands, leased, results, inbox} \subseteq SUBSET Jobs
    /\ counts \in [Versions \X Stages -> Nat]
    /\ {dsl, artifact, published} \subseteq Versions \cup {0}
    /\ cancelled \subseteq Versions

CurrentDSL == phase \in ActivePhases \cup {"COMPLETED"} => dsl = execution
BoundedLease == active # NoJob => /\ phase \in ActivePhases
                                      /\ active = Job(Stage, attempt)
                                      /\ active \in leased
PublicationRequiresApproval ==
    /\ (published # 0 => /\ phase = "COMPLETED"
                         /\ published = execution
                         /\ artifact = execution
                         /\ counts[<<execution, "quality">>] = 1)
    /\ (phase = "COMPLETED" => published = execution)

CancelledCannotPublish == /\ published \notin cancelled
                          /\ (phase = "CANCELLED" => active = NoJob)
NoDuplicateTransition == \A key \in Versions \X Stages : counts[key] <= 1
DurableCausality == /\ leased \subseteq commands
                    /\ results \subseteq leased
                    /\ inbox \subseteq results
                    /\ \A key \in Versions \X Stages :
                       counts[key] = Cardinality({job \in inbox : <<job.execution, job.stage>> = key})

=============================================================================
