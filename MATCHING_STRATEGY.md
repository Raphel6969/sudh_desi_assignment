# Matching strategy

## Candidate preparation

Names are Unicode-normalized, lowercased, punctuation-normalized, and
whitespace-normalized without deleting descriptors such as `Organic`, `Fresh`,
or `Green`. Token-order keys help compare reordered names. Unit conversion is
restricted to compatible dimensions: mass to mass, volume to volume, and exact
count units. No mass-to-volume conversion is attempted without density data.

Numeric sizes and ranges are represented in canonical units. Unknown size,
category, or brand remains unknown. Catalogue quantity plus unit is preferred
when a textual child variant does not provide a numeric size.

## Candidate generation and workers

The blocking stage rejects configured category conflicts, then ranks candidates
using shared name tokens, category compatibility, and size compatibility. It
keeps up to the configured candidate limit. A size mismatch is evidence for
ranking and review; it is not silently interpreted as a match.

Exact matching accepts only unique item codes or a unique normalized parent and
variant identity. Repeated IDs or codes are collisions. Fuzzy matching combines
`ratio`, `WRatio`, `token_sort_ratio`, and `token_set_ratio`; with RapidFuzz
installed these are RapidFuzz signals. If it is missing, the standard-library
fallback can order review candidates but the fuzzy worker is marked
`UNAVAILABLE`, its score is excluded from confidence, and semantic matching is
requested instead of treating fallback scores as RapidFuzz evidence.

Attribute checks can reject incompatible category, size, unit dimensions, and
brand. Semantic similarity is run after exact and fuzzy/attribute stages when
the top fuzzy candidate is below 95, the top-candidate margin is below 8, or
fuzzy evidence is unavailable. The configured local model creates normalized
embeddings in batches and cosine similarity is mapped to a 0–100 ranking scale.
Semantic evidence cannot override hard attribute conflicts.

Parent-category equality alone does not verify a populated subcategory. A
parent-only supplier mapping leaves the candidate category evidence unknown and
blocks automatic approval until the taxonomy relationship is explicit.
Catalogue inventory units are checked separately from variant size: a weight
printed in a `Piece` variant is not a conversion rule from kg to Piece.

## Confidence and updates

Default weights are name 35%, semantic 25%, category 15%, variant/size 20%, and
other attributes 5%. Missing signals are omitted from the weighted mean and
reduce evidence coverage; they are never filled with a perfect score. Evidence
coverage below 60% routes the record to review. Scores at least 95 are high
confidence, 80–94 require review, and scores below 80 are unmatched. A top
candidate must lead by at least 8 points for automatic updates.

Automatic updates additionally require compatible known critical attributes,
valid incoming sale price and MRP, valid delivery arithmetic, and a catalogue
stock value below the configured review threshold. The stock increment is the
validated count of packs, not the farmer's delivered base quantity. Fractional
increments remain supported.

The report labels the weighted score as a similarity score, records evidence
coverage, and lists the strategies used for each decision. Worker execution
counts are reported separately from the primary exact/fuzzy/semantic method
assigned to the selected candidate. Missing or skipped evidence is not filled
with a match score.

These scores express ranking strength under configured rules; they are not
statistically calibrated probabilities. Manual review remains necessary for
ambiguous, unmatched, unusual-stock, or insufficient-evidence cases.
