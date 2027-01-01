-- Jobs. These two tables have no wall, because a worker takes jobs of every company. So they hold
-- identifiers and the signed credential, and nothing a person wrote.
--
-- A worker takes a job by raising lease_number. It may finish only while that number is still its
-- own, so a worker that was slow or thought dead changes nothing.

CREATE TABLE turn_queue (
    company_id uuid NOT NULL,
    turn_id uuid NOT NULL,
    credential text NOT NULL CHECK (credential ~ '^[A-Za-z0-9_.-]+$' AND octet_length(credential) <= 2000),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    lease_number bigint NOT NULL DEFAULT 0 CHECK (lease_number >= 0),
    leased_until timestamptz,
    queued_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, turn_id),
    FOREIGN KEY (company_id, turn_id) REFERENCES turn
);
CREATE INDEX ON turn_queue (queued_at);
GRANT INSERT (company_id, turn_id, credential) ON turn_queue TO penstroke_front_door;
GRANT SELECT, DELETE, UPDATE (attempts, lease_number, leased_until)
    ON turn_queue TO penstroke_agent_worker;

-- The foreign key means that a job can exist only for a saved decision. Without it, a job queued
-- too early would be refused, and that refusal would block the real approval.
CREATE TABLE action_queue (
    company_id uuid NOT NULL,
    person_no integer NOT NULL,
    proposal_id uuid NOT NULL,
    decision_id uuid NOT NULL,
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    lease_number bigint NOT NULL DEFAULT 0 CHECK (lease_number >= 0),
    leased_until timestamptz,
    queued_at timestamptz NOT NULL DEFAULT now(),
    needs_operator boolean NOT NULL DEFAULT false, -- failed too often; waits for a person
    PRIMARY KEY (company_id, decision_id),
    FOREIGN KEY (company_id, person_no, proposal_id, decision_id)
        REFERENCES decision (company_id, person_no, proposal_id, decision_id)
);
CREATE INDEX ON action_queue (queued_at) WHERE NOT needs_operator;
GRANT INSERT (company_id, person_no, proposal_id, decision_id)
    ON action_queue TO penstroke_front_door;
GRANT SELECT, DELETE, UPDATE (attempts, lease_number, leased_until, needs_operator)
    ON action_queue TO penstroke_action_service;
GRANT SELECT, UPDATE (attempts, lease_number, leased_until, needs_operator)
    ON action_queue TO penstroke_operator;
