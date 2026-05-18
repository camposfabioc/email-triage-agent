Requirements:
- the triage should run everyday at 7AM
- it should classify email in ACTION, FYI or NOISE
    - ACTION emails requires my response, decision or task from my end (invitations, direct messages adressed to me, flight updates, medical appointments, bills to pay, etc)
    - FYI emails are relevant information with no explicity action (purchase confirmations, shared documents, etc)
    - NOISE emails are irelevant information (newsletters, marketing emails, automatic notifications, etc)
- it should use local LLM to do the classification
- it should have an orchestrator layer
- it should provide the output in the format [CATEGORY] - [SUMMARY] (being sumarry a 1 sentence summary of the email)
- the output should be sent via telegram to myself
