# Event schema

Every temporary probe records only: `caseId`, `event`, `timestamp`, `route`, and the relevant state transition. Keep payloads serializable, bounded, and free of credentials or user content. Use the existing test/browser console facilities; never introduce a new global logger.
