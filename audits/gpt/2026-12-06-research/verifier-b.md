#### Verifier B · Sharpe-difference gradient · 2026-12-06 UTC

Audit context `sasasqt/invest@c6c7191c2c0ed2a79bdfdaa02b9cec9c968b18f6`. **Close the reported print-error question for the inspected journal facsimile and January working paper. Classify the inconsistent normalized text as a math-extraction hazard. Keep the independent derivative acceptance control under R-2026-12-06-M1.** Each rendered page visibly shows a minus before the third component's `1/2` and a positive fourth component. This matches direct differentiation of Eq. (2) and the original PDF text layers.

| Source | Location visually checked | PDF SHA-256 |
| --- | --- | --- |
| Ledoit and Wolf, *Journal of Empirical Finance* 15 (2008), 850–859, DOI `10.1016/j.jempfin.2008.03.002` | Printed p. 852, PDF page 3, gradient immediately after Eq. (4) | `759e3b02bbf03f8f4af3914b32288dbe49d2f42cd769a069d5c53984ffd238af` |
| Ledoit and Wolf, University of Zurich Working Paper No. 320, January 2008 | Printed p. 4, PDF page 5, Eq. (2) and gradient immediately after Eq. (4) | `d18e5906d5e3c202c3cfe719d75a940b8cfbf4a50bf84b4aac2a750d7f3dafec` |

Downloaded the two PDFs and rasterized the cited pages at 180 dpi with `pdftoppm`. The journal's layout-preserving text extraction encodes minus as U+0002 in both `c−a²` and before the third numerator. The UZH working paper's corresponding minus is explicit. [Journal facsimile at p. 852](https://repec.udesa.edu.ar/pub/Finanzas/Journals/Journal%20of%20Empirical%20Finance/Vol15_2008/Issue%205/Robust-performance-hypothesis-testing-with-the-Sharpe-ratio_Ledoit_2008.pdf#page=3) · [January UZH working paper at p. 4](https://www.econ.uzh.ch/apps/workingpapers/wp/iewwp320.pdf#page=5)

For `v=c−a²>0` and `w=d−b²>0`, Eq. (2) is `a/√v−b/√w`. Its third and fourth partial derivatives are `−a/(2v^(3/2))` and `b/(2w^(3/2))`. A hypothetical sign error in an implementation can alter the covariance-based variance and standard error in Eq. (5). The claim here concerns the displayed gradient in two identified PDF editions.

**Closing check.** The deciding visual comparison and differentiation are complete. The separately hosted [author copy](https://www.ledoit.net/Robust_Sharpe_2008.pdf) returned HTTP 503 on direct retrieval and its bytes remain unchecked. Other editions, the authors' computation packages, repository behavior, and inference calibration are outside this round.
