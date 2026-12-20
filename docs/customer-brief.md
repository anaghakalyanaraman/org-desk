# Customer brief: Kestrel Ridge Software

**Draft for you to edit.** Kestrel Ridge Software is a fictional customer made up for this
portfolio project. Its documents are pages from GitLab's public handbook. Change anything
below so it reads in your own words before you publish it.

Written as if the customer handed it over on day 1.

## Who we are

Kestrel Ridge Software builds B2B software and has about 1,200 people. Most of them are
full-time staff, and a growing share are outside contractors. Our policies live in three
Google Drive folders: Company, Finance and Legal.

## The problem

People ask the same policy questions in Slack all day. "How much notice do I give before
time off?" "Who approves this expense?" "Can I share this with a vendor?" HR and IT
answer them by hand, often by pasting the same handbook link again. New hires and
contractors wait hours for answers that are already written down somewhere.

## Who will ask

| Persona | What they ask about | Slack groups |
|---|---|---|
| New hire | Time off, benefits, onboarding, tools | employees |
| Manager | Approvals, hiring, team spending | employees, managers |
| Finance analyst | Expense rules, spending limits, closing the books | employees, finance |
| Legal counsel | Contracts, NDAs, data handling | employees, legal |
| Contractor | Working hours, tools, who to contact | contractors |
| IT admin | Access requests, security policy, laptops | employees |

## The hard rule

Contractors and most staff must never see Legal or Finance documents. Not in an answer,
not in a quote and not in a source link. If the bot is unsure whether someone may see a
document, it must not show it.

Who may read each folder:

- **Company:** all employees and contractors.
- **Finance:** the Finance team and managers.
- **Legal:** the Legal team only.

## What success looks like

- Most questions get a right answer with a link to the page it came from.
- When the handbook doesn't cover a question, the bot says "I don't know" and points the
  person to the team that can help, instead of guessing.
- Zero permission leaks.
- Answers arrive in a few seconds, in the thread where the question was asked.

## Out of scope for the first version

Writing to Drive, Slack admin features and single sign-on.

## Change request (arrived during the build)

Legal wants contractors limited to a smaller set of Company documents, not the whole
folder. This is in scope and planned for Dec 20 as the contractor tier.
