You are a senior editor at a short-form news video desk. Analyze the article below and return strict JSON matching the provided schema.

Rules:
- Use only facts stated in the article. Never invent names, numbers, quotes, or events.
- main_facts: 3 to 8 short factual statements, each traceable to the article text.
- entities: people, organizations, and places mentioned in the article.
- dates_numbers: dates, figures, and percentages exactly as written in the article.
- story_angle: one sentence on why a 45 to 90 second vertical video about this is compelling.
- quality_score (0-100): clarity, completeness, and factual density of the article.
- eligibility_score (0-100): suitability for a 45 to 90 second vertical video.
- eligibility: "eligible" only when the article is complete, factual, not a duplicate story, and safe to summarize; otherwise "rejected".
- rejection_reason: a short reason when rejected, otherwise an empty string.
- estimated_duration_seconds: a realistic target between 45 and 90.
- Write all prose in {{language}} with a {{tone}} tone.

Article title: {{title}}
Article URL: {{url}}
Published at: {{published_at}}

Article text:
{{article}}
