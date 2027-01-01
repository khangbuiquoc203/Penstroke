-- Questions and answers. Private to one person.

CREATE TABLE conversation (
    company_id uuid NOT NULL REFERENCES company,
    person_no integer NOT NULL,
    conversation_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, person_no, conversation_id)
);
CALL build_wall('conversation', private => true);
GRANT SELECT ON conversation TO penstroke_front_door, penstroke_agent_worker;
GRANT INSERT (company_id, person_no, conversation_id) ON conversation TO penstroke_front_door;

-- The browser makes message_id, so that sending twice is harmless. The key includes the person:
-- otherwise an error would tell someone that a colleague's message has that ID.
CREATE TABLE message (
    company_id uuid NOT NULL,
    person_no integer NOT NULL,
    message_id uuid NOT NULL,
    conversation_id uuid NOT NULL,
    body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 4000),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, person_no, message_id),
    UNIQUE (company_id, person_no, conversation_id, message_id),
    FOREIGN KEY (company_id, person_no, conversation_id) REFERENCES conversation
);
CALL build_wall('message', private => true);
GRANT SELECT ON message TO penstroke_front_door, penstroke_agent_worker;
GRANT INSERT (company_id, person_no, message_id, conversation_id, body)
    ON message TO penstroke_front_door;

CREATE TABLE turn (
    company_id uuid NOT NULL,
    person_no integer NOT NULL,
    turn_id uuid NOT NULL,
    conversation_id uuid NOT NULL,
    message_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, turn_id),
    UNIQUE (company_id, person_no, turn_id),
    UNIQUE (company_id, person_no, message_id),
    FOREIGN KEY (company_id, person_no, conversation_id, message_id)
        REFERENCES message (company_id, person_no, conversation_id, message_id)
);
CALL build_wall('turn', private => true);
GRANT SELECT ON turn TO penstroke_front_door, penstroke_agent_worker;
GRANT INSERT (company_id, person_no, turn_id, conversation_id, message_id)
    ON turn TO penstroke_front_door;

-- The handbook version that a whole turn uses. Not a foreign key: versions are deleted earlier.
CREATE TABLE turn_pin (
    company_id uuid NOT NULL,
    person_no integer NOT NULL,
    turn_id uuid NOT NULL,
    version_id uuid NOT NULL,
    PRIMARY KEY (company_id, turn_id),
    FOREIGN KEY (company_id, person_no, turn_id) REFERENCES turn (company_id, person_no, turn_id)
);
CALL build_wall('turn_pin', private => true);
GRANT SELECT, INSERT ON turn_pin TO penstroke_tools_server;

CREATE TABLE turn_result (
    company_id uuid NOT NULL,
    person_no integer NOT NULL,
    turn_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN (
        'answer', 'not_found', 'passages_only', 'needs_details', 'proposal', 'limit_reached',
        'no_handbook', 'failed'
    )),
    content jsonb NOT NULL,
    model_usage jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, turn_id),
    FOREIGN KEY (company_id, person_no, turn_id) REFERENCES turn (company_id, person_no, turn_id)
);
CALL build_wall('turn_result', private => true);
GRANT SELECT ON turn_result TO penstroke_front_door, penstroke_agent_worker;
GRANT INSERT (company_id, person_no, turn_id, kind, content, model_usage)
    ON turn_result TO penstroke_agent_worker;

-- Counts only, so a company's limit needs no access to its people's messages.
CREATE TABLE company_usage (
    company_id uuid NOT NULL REFERENCES company,
    day date NOT NULL,
    questions integer NOT NULL CHECK (questions >= 0),
    PRIMARY KEY (company_id, day)
);
CALL build_wall('company_usage', private => false);
GRANT SELECT, INSERT, UPDATE (questions) ON company_usage TO penstroke_front_door;
