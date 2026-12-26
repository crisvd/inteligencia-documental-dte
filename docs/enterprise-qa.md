# Questions an accounts-payable or compliance team would ask

**Does a CONSISTENT result mean the SII accepted the invoice?** No. It means the XML is internally consistent (RUTs, arithmetic, dates, TED fields, folio range). The signature, the CAF and the SII's own state are not verified. The tool prints that on every run.

**Why compare the PDF with the XML at all, if we have the XML?** Because the person approving reads the PDF. The comparison catches a PDF that was edited or that does not belong to that XML. Measured on synthetic edits: 100% at low noise, including a consistent edit of net, IVA and total that passes every arithmetic rule on the PDF alone.

**How good is the reading on real scanned invoices?** Unknown. Real OCR now runs (RapidOCR), but only on this repository's own synthetic template with blur, noise, skew, low resolution and JPEG damage applied to the image by us. On that, amounts, RUTs and folios were read correctly under moderate damage; under the combined harsh condition the tool flags every document, including untouched ones. Run it on a sample of your own documents before believing any number.

**What happens when a field cannot be read?** The answer is REVIEW, never OK. That has a price: with heavy damage (noise 3) more than half of the untouched documents went to a person in the synthetic test. Whether that is acceptable depends on what a review costs you.

**Does it verify the digital signature now?** The logic is real: XMLDSig (digest, RSA signature, certificate chain and validity, wrapping and URI attacks) and the TED/CAF signatures. But it can only verify against trust anchors you give it, and this repository only ships self-generated test ones, because a real SII CAF and certificate cannot be had at zero cost. A pass says `..._VERIFIED_AGAINST_TEST_KEY`. It does not mean the SII would accept the document.

**What does the signature check add if the XML already agrees with the PDF?** It detects an XML that was edited after signing and, through the TED, an insider with the company's signing certificate who edits an amount and re-signs: that person cannot forge the CAF-key signature. Neither is possible to see from consistency alone.

**Can a malicious XML hurt us?** The parser refuses DTDs, entities, external references and documents over 5 MB, before reading any element, and is tested against file and HTTP entities, billion laughs and random corruption. It does not limit nesting depth.

**Does it need a model or an API key?** No. It is deterministic code and runs offline.

**Does it handle all document types?** Types 33, 34, 39, 56 and 61. Anything else (for example guía de despacho 52 or export invoices) is reported for a person.

**Is a different PDF layout a problem?** Yes. The extractor is anchored on the labels of one printed template. A different issuer layout needs new patterns, and the extractor will return "unreadable" rather than guess.

**How are duplicates detected?** Same issuer + type + folio within the batch you give it. Across days you need a store; this tool keeps none.

**What data does it keep?** None. It reads files and prints results; the evals write only synthetic data.

**Could we use it as the control for payments?** Not by itself. It would be one control among others: SII status check, signature verification, purchase-order matching, approval limits. It does none of those.

**What would you build next?** Run the signature layer against real, consented documents and the SII's real certificates, validate against the official XSD, test OCR on a labelled sample of real scans with more than one template, check revocation and the envelope signature, and keep the duplicate state in a database.
