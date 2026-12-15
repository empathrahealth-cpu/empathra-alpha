# Empathra Founding 20 — SDR development workflow

This project is isolated on \`feature/empathra-sdr\`; Emma production remains on \`main\`.

## Status
- Private dashboard: Render \`empathra-sdr\`, HTTP Basic authenticated.
- Branded email: \`founding20.py\` + \`templates/founding20.html\`, \`templates/founding20.txt\`, approved inline logo and session photo.
- Durable state: Render PostgreSQL for prospects, activities and suppressions.
- The Namecheap email plugin can read mailbox folders from ChatGPT. It **does not** run a background campaign or automatically update PostgreSQL.
- The independent weekday prospect-research automation is **not** an importer. Research output must be verified and manually imported.
- Campaign delivery is **OFF**, controlled by \`SEND_ENABLED=false\`. Legacy SQLite \`sdr.py\` is dry-run-only and cannot send.

## Verified prospect import (manual, no sending)

The JSON array must contain all eight public B2B fields:

\`\`\`json
[{
  "practice_name": "Sample Behavioral Health",
  "email": "contact@example.org",
  "website": "https://example.org",
  "source_url": "https://example.org/contact",
  "contact_name": "Practice team",
  "personalization": "Your published site lists outpatient counseling.",
  "business_phone": "555-555-0100",
  "county": "Gwinnett"
}]
\`\`\`

The example is fictional; never import it. Do not invent people, contacts, credentials or practice descriptions. Never store patient information or PHI.

On Render **Shell** from \`empathra_sdr\`:

\`\`\`bash
python postgres_sdr.py import /path/to/verified-prospects.json
python postgres_sdr.py list
python postgres_sdr.py dry-run
\`\`\`

New prospects are imported with \`approved=false\`, irrespective of any \`approved\` value in source JSON. Import deduplicates by email and respects durable suppression records. Existing contact rows are never overwritten automatically.

## Contact review

Review the practice's public site and source link, then individually approve an email:

\`\`\`bash
python postgres_sdr.py approve contact@example.org
python postgres_sdr.py dry-run
\`\`\`

\`approve\` refuses suppressed addresses. Manual opt-outs:

\`\`\`bash
python postgres_sdr.py suppress contact@example.org
\`\`\`

Never mass-approve, and never import addresses harvested from patient records.

## Gated send command — DO NOT USE UNTIL LAUNCH APPROVAL

\`python postgres_sdr.py send\` requires all of the following:
- Explicit campaign authorization and \`SEND_ENABLED=true\`;
- \`SDR_IMAP_CHECK_ENABLED=true\` and functioning Namecheap IMAP reply scan;
- approved and unsuppressed recipients in PostgreSQL;
- Namecheap SMTP and IMAP credentials, verified business postal address;
- max five recipients per run, and no repeated \`sent\` or unresolved \`drafted\` attempts.

On SMTP uncertainty an attempt is reserved as \`drafted\` and excluded from future sends until manually investigated. There is no automatic schedule. Confirm SPF, DKIM and DMARC, legal compliance and the correct mailbox sender before launch.

## Tests and deploy

\`\`\`bash
python -m unittest discover -s tests
\`\`\`

Render build runs tests automatically and aborts deployment on failure.
