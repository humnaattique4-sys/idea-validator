# Treat hours_per_week as per person

Status: Accepted
Context: The profile has hours_per_week, weeks_available and team_size, but the spec does not say whether hours_per_week is per person or for the whole team. The feasibility gate compares estimated build effort with available hours.
Options: (1) hours_per_week is for the whole team, (2) hours_per_week is per person
Decision: Per person. available_hours = hours_per_week * weeks_available * team_size, set in config/verdict.yaml.
Why: Students naturally state their own weekly time. A team of two with 10 h/week each has 20 h/week in total.
Cost: If a student enters a team total, available hours are overstated and the feasibility gate is too lenient. The profile form must say "per person".
AI use: Drafted by AI, options checked and edited by us.
