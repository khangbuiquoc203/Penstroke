-- Proposals, a person's decision on them, and what was done. Rows are only ever added.
--
-- No column can hold free text, not even inside JSON. That keeps words from a model or a handbook
-- away from the action service.

CREATE TABLE proposal (
    company_id uuid NOT NULL,
    person_no integer NOT NULL,
    proposal_id uuid NOT NULL,
    turn_id uuid NOT NULL, -- not a foreign key: turns are deleted earlier
    kind text NOT NULL CHECK (kind = 'leave'),
    leave_type text NOT NULL,
    starts_on date NOT NULL,
    ends_on date NOT NULL CHECK (ends_on >= starts_on AND ends_on - starts_on < 366),
    days_by_year jsonb NOT NULL
        CHECK (days_by_year::text ~ '^\{("[0-9]{4}": [1-9][0-9]*(, )?)+\}$'),
    remaining_before jsonb NOT NULL
        CHECK (remaining_before::text ~ '^\{("[0-9]{4}": -?[0-9]+(, )?)+\}$'),
    flags text[] NOT NULL CHECK (
        flags <@ '{over_balance, uses_most_of_balance, starts_in_past, long_absence}'
    ),
    content_hash bytea NOT NULL CHECK (octet_length(content_hash) = 32),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL DEFAULT now() + interval '24 hours',
    PRIMARY KEY (company_id, proposal_id),
    UNIQUE (company_id, turn_id),
    UNIQUE (company_id, person_no, proposal_id, content_hash),
    FOREIGN KEY (company_id, leave_type) REFERENCES leave_type
);
CREATE INDEX ON proposal (company_id, person_no, created_at);
CALL build_wall('proposal', private => true);
GRANT SELECT ON proposal TO
    penstroke_front_door, penstroke_tools_server, penstroke_action_service;
GRANT INSERT (
    company_id, person_no, proposal_id, turn_id, kind, leave_type, starts_on, ends_on,
    days_by_year, remaining_before, flags, content_hash
) ON proposal TO penstroke_tools_server;

-- The foreign key includes the hash, so nobody can decide on content other than what is stored.
CREATE TABLE decision (
    company_id uuid NOT NULL,
    person_no integer NOT NULL,
    decision_id uuid NOT NULL,
    proposal_id uuid NOT NULL,
    content_hash bytea NOT NULL,
    decided_by integer NOT NULL CHECK (decided_by = person_no), -- only for oneself, in v0.1
    verdict text NOT NULL CHECK (verdict IN ('approve', 'reject')),
    decided_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, decision_id),
    UNIQUE (company_id, proposal_id),
    UNIQUE (company_id, person_no, proposal_id, decision_id),
    FOREIGN KEY (company_id, person_no, proposal_id, content_hash)
        REFERENCES proposal (company_id, person_no, proposal_id, content_hash)
);
CALL build_wall('decision', private => true);
GRANT SELECT ON decision TO penstroke_front_door, penstroke_action_service;
GRANT INSERT (
    company_id, person_no, decision_id, proposal_id, content_hash, decided_by, verdict
) ON decision TO penstroke_front_door;

-- One action per proposal, whatever goes wrong elsewhere: this is the last line of defence.
CREATE TABLE action (
    company_id uuid NOT NULL REFERENCES company,
    person_no integer NOT NULL,
    action_id uuid NOT NULL,
    proposal_id uuid NOT NULL, -- not a foreign key: proposals are deleted earlier
    outcome text NOT NULL CHECK (outcome IN ('done', 'refused')),
    reason text CHECK (reason IN (
        'expired', 'content_mismatch', 'not_active', 'over_balance', 'overlap',
        'rejected_or_missing_decision'
    )),
    leave_type text NOT NULL,
    starts_on date NOT NULL,
    ends_on date NOT NULL CHECK (ends_on >= starts_on),
    days_by_year jsonb NOT NULL
        CHECK (days_by_year::text ~ '^\{("[0-9]{4}": [1-9][0-9]*(, )?)+\}$'),
    acted_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, action_id),
    UNIQUE (company_id, proposal_id),
    CHECK ((outcome = 'refused') = (reason IS NOT NULL))
);
CREATE INDEX ON action (company_id, person_no);
CALL build_wall('action', private => true);
GRANT SELECT ON action TO
    penstroke_front_door, penstroke_tools_server, penstroke_action_service, penstroke_operator;
GRANT INSERT (
    company_id, person_no, action_id, proposal_id, outcome, reason, leave_type, starts_on, ends_on,
    days_by_year
) ON action TO penstroke_action_service;

-- A full copy, so that it still explains an action after everything else is deleted.
CREATE TABLE audit_entry (
    company_id uuid NOT NULL REFERENCES company,
    person_no integer NOT NULL,
    audit_id uuid NOT NULL,
    action_id uuid NOT NULL, -- not a foreign key: actions may be deleted earlier
    proposal_id uuid NOT NULL,
    content_hash bytea NOT NULL CHECK (octet_length(content_hash) = 32),
    leave_type text NOT NULL,
    starts_on date NOT NULL,
    ends_on date NOT NULL,
    days_by_year jsonb NOT NULL
        CHECK (days_by_year::text ~ '^\{("[0-9]{4}": [1-9][0-9]*(, )?)+\}$'),
    decided_by integer NOT NULL,
    decided_at timestamptz NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('done', 'refused')),
    reason text CHECK (reason IN (
        'expired', 'content_mismatch', 'not_active', 'over_balance', 'overlap',
        'rejected_or_missing_decision'
    )),
    acted_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, audit_id),
    UNIQUE (company_id, action_id),
    CHECK ((outcome = 'refused') = (reason IS NOT NULL))
);
CALL build_wall('audit_entry', private => true);
GRANT INSERT (
    company_id, person_no, audit_id, action_id, proposal_id, content_hash, leave_type, starts_on,
    ends_on, days_by_year, decided_by, decided_at, outcome, reason
) ON audit_entry TO penstroke_action_service;
