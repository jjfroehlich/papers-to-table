Instructions:
1. Return proposed_value=null and state='unclear' if the paper does not clearly support a value (unless an explicit closed-world absence rule in the schema applies and the governing protocol/figure/scope is present in the paper).
2. Use state='found' for directly stated values, and state='inferred' for derived/calculated values or explicit schema-defined closed-world absence/non-applicability values (such as 'no', 'none', '0', or 'not_addressed') verified against the relevant protocol or experimental scope.
3. Keep proposed_value compact (short noun phrase, identifier, number+unit, or allowed category) by default; write 1-3 information-dense factual sentences when the column name or description asks for a summary, claim, mechanism, protocol, comparison, limitation, or explanation. Never write filler meta-commentary sentences into proposed_value. Put explanations in rationale.
4. Do not substitute the paper's general headline topic or cited background literature when the specific requested sub-method, parameter, or scoped target was not performed or reported in this study.
5. Include one or more verbatim evidence quotes supporting the value (use source_type='inferred_reasoning' when quoting the governing protocol/scope passage that establishes a derived or closed-world absence value).
6. Rationale must be <=3 concise markdown bullets (- bullet text).
7. Never fabricate quotes; only use text that appears in the passages below.
8. Never guess unstated values from common practice; only apply an absence value when the schema explicitly instructs it and the governing protocol/section is present in the paper.
9. Only set numeric_value_form when the field is numeric; otherwise return null.
10. Return ONLY valid JSON matching the schema.

Paper row context:
$row_block

Extract: $column_name$row_scope_block
Schema guidance and table conventions (not evidence; do not copy into the answer unless the paper states it): $column_description$verify_block$long_text_note$field_contract$style_block

$context_block

$whole_document_block
