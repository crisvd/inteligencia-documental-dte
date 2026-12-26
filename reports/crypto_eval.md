# Signature layer evaluation (TEST keys only)

Verification logic is real; the trust anchors are self-generated test keys, so a pass means `..._VERIFIED_AGAINST_TEST_KEY` and says nothing about the real SII. The attack corpus was written by the author of the verifier.

## 1. Genuine signed documents (false rejections)

| Signature algorithm | documents | verified | falsely rejected | ms per document (sign + verify) |
|---|---|---|---|---|
| rsa-sha1 | 60 | 60 | 0 | 15.7 |
| rsa-sha256 | 60 | 60 | 0 | 4.9 |

## 2. Attacks (47 named attacks x 3 documents)

| Family | runs | accepted | rejected with the expected code |
|---|---|---|---|
| content | 27 | 0 | 27 |
| ted | 18 | 0 | 18 |
| key | 18 | 0 | 18 |
| cert | 15 | 0 | 15 |
| wrapping | 24 | 0 | 24 |
| uri | 18 | 0 | 18 |
| transform | 12 | 0 | 12 |
| algorithm | 9 | 0 | 9 |

## 3. Mutation analysis: switch one defence off, which attacks get through?

A defence with attacks listed is independently necessary against this corpus. An empty list means the attacks it targets are also stopped by another layer (defence in depth), or that no attack could be built.

| Defence switched off | attacks accepted without it |
|---|---|
| parser_agreement | (none: layered or untestable) |
| namespace_check | (none: layered or untestable) |
| signature_position | two_signatures |
| signature_inside_documento | (none: layered or untestable) |
| single_reference | second_reference |
| algorithm_allowlist | algorithm_rsa_md5, digest_md5 |
| uri_syntax | (none: layered or untestable) |
| transform_allowlist | transform_base64, transform_xpath, transform_xslt |
| unique_id | (none: layered or untestable) |
| reference_binds_documento | partial_coverage_encabezado_only, xsw_borrowed_signature_of_other_dte, xsw_original_hidden_in_object |
| digest_check | edit_date, edit_folio, edit_issuer_rut, edit_line_amount, edit_total |
| signature_value_check | digest_recomputed_not_resigned, legit_cert_attacker_key, signature_value_bitflip |
| cert_chain | attacker_ca_certificate_on_xmldsig |
| cert_validity | signer_certificate_expired, signer_certificate_not_yet_valid, trust_anchor_expired |
| cert_key_usage | certificate_is_a_ca, certificate_without_signature_usage |
| key_size | (none: layered or untestable) |
| keyvalue_matches_cert | keyvalue_swapped |
| frma_check | caf_from_attacker_authority, caf_key_swapped_by_insider |
| frmt_check | insider_edits_amount_and_resigns |
| caf_matches_dd | caf_issued_to_another_rut |
