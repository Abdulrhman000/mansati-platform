# Zeroing-Bureaucracy and Automation Engine — Reference Brief (T-200 research half)

| Field | Value |
|---|---|
| Purpose | Ground the engine design in official and credible practice. This file contains no platform code. |
| Research date | 2026-12-11 |
| Status | Research input for the T-200 gate. It is not a decision record. Decisions go into ADRs. |
| Marker | `[تحقق]` = not confirmed from an official source, or confirmed only from news or secondary sources. Verify before the engine depends on it. |
| Quoting rule | At most one direct quote per source, under 15 words. Everything else is paraphrased. |

## How to read this brief

Every reference section has the same four parts:

1. **Essence**: what the reference is and who issued it.
2. **Key concepts**: a table with the English term, the official Arabic term where one was found, and the source.
3. **Computable criteria**: measures, scales or rules that an engine can compute from data.
4. **Engine implications**: what the reference demands of the engine design.

Arabic terms are the official ones where an official Arabic source was found. Where only an English official source was found, the Arabic column holds the term the request supplied, or a term from Arabic news, and is marked `[تحقق]`. No translations were invented.

---

## Part A — UAE references

### A1. Zero Government Bureaucracy Programme (برنامج تصفير البيروقراطية الحكومية)

**Essence**

- A federal programme launched in November 2023. It directs ministries and federal entities to cancel redundant procedures, cut procedure time and remove unnecessary requirements, with immediate implementation by each entity. Source: [u.ae ZGB page](https://u.ae/en/about-the-uae/strategies-initiatives-and-awards/strategies-plans-and-visions/government-services-and-digital-transformation/zero-government-bureaucracy-programme); Arabic page: [u.ae/ar](https://u.ae/ar/about-the-uae/strategies-initiatives-and-awards/strategies-plans-and-visions/government-services-and-digital-transformation/zero-government-bureaucracy-programme).
- **Phase 1 targets.** Cancel at least 2,000 government procedures, halve procedure time, and remove all unnecessary bureaucracy by the end of 2024. The listed mechanisms are consolidating similar procedures, removing superfluous steps and speeding up delivery. Source: [u.ae ZGB page](https://u.ae/en/about-the-uae/strategies-initiatives-and-awards/strategies-plans-and-visions/government-services-and-digital-transformation/zero-government-bureaucracy-programme).
- **Phase 1 reported results** (official Media Office, 16 June 2025):
  - more than 4,000 procedures eliminated;
  - 1,600 redundant requirements removed;
  - service delivery time cut by more than 70%;
  - more than 12 million customer hours saved;
  - AED 1.12 billion saved annually;
  - 200 million annual transactions streamlined;
  - 30+ entities and 690 teams took part.

  Source: [UAE Media Office, Phase 2 launch](https://mediaoffice.ae/en/news/2025/june/16-06/mohammed-bin-rashid-launches-phase-2-of-zero-bureaucracy-programme).
- **Phase 2** was launched on 16 June 2025. Its aims are:
  - fewer procedures and fewer redundant requirements *between* entities;
  - "zero digital bureaucracy", including streamlined apps and fewer of them;
  - 24-hour uptime of digital systems;
  - stronger digital integration between entities.

  The official release gives no numeric Phase 2 targets. Source: [UAE Media Office](https://mediaoffice.ae/en/news/2025/june/16-06/mohammed-bin-rashid-launches-phase-2-of-zero-bureaucracy-programme). A news report gives a further "at least 2,000 procedures / about 50% time" target with an economic-sector focus `[تحقق]` ([Gulf News](https://gulfnews.com/uae/government/uae-doing-away-with-2000-government-procedures-saving-50-per-cent-of-time-1.103333829)).
- **What counts as bureaucracy.** At a Cabinet Office workshop, the programme named the targets as numerous, repeated or conflicting requirements and long procedure durations. `[تحقق]`: workshop report in news, not a published official criteria document. Source: [Emarat Al Youm, 29 Mar 2024](https://www.emaratalyoum.com/local-section/other/2024-03-29-1.1839304).
- **Evaluation axes.** The same workshop presented four axes: impact, involvement of entities and individuals, compliance with targets, and employee empowerment. No weights were published. `[تحقق]` Source: [Emarat Al Youm](https://www.emaratalyoum.com/local-section/other/2024-03-29-1.1839304).
- **Inputs used to set priorities.** Participatory design workshops, dialogue sessions, the "Customer Pulse" feedback system, mystery shoppers and social media. `[تحقق]` Source: as above.
- **Awards.** The programme has an AED 7 million award for the best federal teams ([UAE Media Office](https://mediaoffice.ae/en/news/2025/june/16-06/mohammed-bin-rashid-launches-phase-2-of-zero-bureaucracy-programme)). In its second cycle the award reportedly had seven categories, including best team, business-sector impact, digital zero-bureaucracy and community engagement, and covered about 32 entities `[تحقق]` ([Al Ain News](https://al-ain.com/article/mohammed-bin-rashid-winners-zero-bureaucracy-award)).
- **How entities report.** No official reporting template, platform or cadence was found in public sources `[تحقق]`. The public evidence shows that each entity had internal zero-bureaucracy teams (690 teams in total) and that results were rolled up nationally as counts of procedures, requirements, time, hours and AED.
- **Update, February 2026.** The programme had eliminated about 4,000 procedures and unlocked about AED 1 billion a year ([Khaleej Times, 5 Feb 2026](https://www.khaleejtimes.com/uae/uae-eliminates-government-procedures-unlocks-dh1-billion), news).

**Key concepts**

| Concept (EN) | Arabic term | Source / status |
|---|---|---|
| Zero Government Bureaucracy Programme | برنامج تصفير البيروقراطية الحكومية | [u.ae/ar](https://u.ae/ar/about-the-uae/strategies-initiatives-and-awards/strategies-plans-and-visions/government-services-and-digital-transformation/zero-government-bureaucracy-programme) |
| Procedure (to cancel) | إجراء | u.ae/ar |
| Unnecessary requirements | الاشتراطات غير الضرورية | Arabic news summary `[تحقق]` |
| Zero digital bureaucracy | تصفير البيروقراطية الرقمية | Al Ain award category `[تحقق]` |
| Zero Bureaucracy Award | جائزة تصفير البيروقراطية | [WAM (ar)](https://www.wam.ae/ar/article/bhx15at-قيادات-حكومية-تؤكد-أهمية-جائزة-تصفير-البيروقراطية) |
| Evaluation axes: impact, involvement, compliance with targets, employee empowerment | الأثر، إشراك الجهات والأفراد، الامتثال للمستهدفات، تمكين الموظفين | Emarat Al Youm `[تحقق]` |

**Computable criteria**

| Metric | Formula | Programme anchor |
|---|---|---|
| Procedures cancelled | count of procedures with status `cancelled` or `merged` against the baseline inventory | Phase 1: ≥ 2,000 nationally |
| Time reduction % | (baseline end-to-end time − current time) ÷ baseline time | ≥ 50% target; > 70% achieved |
| Requirements removed | count of requirements (documents, approvals, conditions) removed against the baseline | 1,600 achieved nationally |
| Customer hours saved per year | Σ over services of (Δ customer time per transaction × annual volume) | 12M+ hours reported |
| Annual saving (AED) | Σ (Δ cost per transaction × annual volume), plus customer-side cost avoided | AED 1.12bn reported |
| Inter-entity redundancy (Phase 2) | count of requirements that duplicate evidence already held by another government entity | Phase 2 focus |
| Digital bureaucracy (Phase 2) | count of redundant digital steps, count of separate apps or portals, and system uptime % (target 24h) | Phase 2 focus |

**Engine implications**

1. **Inventory and baseline come first.** The engine cannot report "cancelled procedures" or "% time saved" without a frozen, versioned baseline for every procedure, step, requirement, SLA and annual volume. The baseline has to be immutable and auditable.
2. **Results must roll up.** National reporting is expressed as counts, percentages, hours and AED. Engine outputs should use the same units, so an entity's results can be aggregated into the national format, even though the official template is `[تحقق]`.
3. **Requirements are first-class records.** Phase 2 focuses on redundancy *between* entities. Each requirement therefore needs a link to the authority that already holds the underlying data (see A2 and B4).
4. **Phase 2 adds digital bureaucracy.** Redundant digital steps, too many apps, and system uptime must be measured as well as paper steps.

---

### A2. UAE Code for Government Services (كود الإمارات للخدمات الحكومية)

**Essence**

- On 23 April 2026 the UAE Cabinet adopted the "UAE Code for Government Services and Zero Bureaucracy". It sets unified national policies and standards to:
  - raise service quality;
  - simplify procedures;
  - improve customer experience;
  - speed up digital transformation across federal entities.

  The official release says it "replaces fragmented approaches with a single federal reference model". Source: [UAE Media Office, Cabinet meeting 23 Apr 2026](https://mediaoffice.ae/en/news/2026/april/23-04/mohammed-bin-rashid-chairs-uae-cabinet-meeting).
- **Policies adopted at the same session** (same source):
  - **Government Services Data Sharing Policy.** Collect data once and reuse it securely across entities, with governance for federal, local and private parties.
  - **Government Services Digital Records Policy.** Digital records become the official source of core data, with a records guide and continuous data-quality requirements.
  - **Agentic AI target.** 50% of federal sectors, services and operations to move to autonomous agentic AI within two years. Leaders and entities will be assessed on adoption, speed of implementation and mastery of AI tools.
- **Eight pillars.** The Code's eight pillars appear in Arabic press coverage of the Cabinet decision, not in the English official release `[تحقق]` ([Al Bayan](https://www.albayan.ae/sports/1216225)). They are listed in the table below.
- **Predecessor framework.** The Code builds on the UAE Government Charter for Future Services (2020). That charter set eight design principles:
  - Human Centered Services;
  - Digital Services by Default;
  - One-time Data Provision;
  - Safe Data and Guaranteed Privacy;
  - Integrated, Varied and Consistent Service Channels;
  - Seamless and Proactive Experience;
  - Listening to Customer's Voice;
  - Value Added Services.

  Sources: [MoF — UAE Government Charter](https://mof.gov.ae/en/the-uae-government-charter/); [u.ae — The UAE Promise](https://u.ae/en/about-the-uae/digital-uae/regulatory-framework/the-uae-promise).
- **Full text.** No public full text of the Code was found. Its standards, thresholds and SLAs are `[تحقق]`.

**Key concepts**

| Concept (EN) | Arabic term | Source / status |
|---|---|---|
| UAE Code for Government Services and Zero Bureaucracy | كود الإمارات للخدمات الحكومية وتصفير البيروقراطية | [Al Bayan](https://www.albayan.ae/sports/1216225); English name in [Media Office](https://mediaoffice.ae/en/news/2026/april/23-04/mohammed-bin-rashid-chairs-uae-cabinet-meeting) |
| Pillar: simpler, easier, faster experience | تجربة أبسط وأسهل وأسرع | Al Bayan `[تحقق]` |
| Pillar: customer first | المتعامل أولاً | Al Bayan `[تحقق]` |
| Pillar: humanising services | أنسنة الخدمات | Al Bayan `[تحقق]` |
| Pillar: consistent experience across channels | اتساق التجربة عبر مختلف قنوات الخدمة | Al Bayan `[تحقق]` |
| Pillar: flexible, secure digital systems | أنظمة رقمية مرنة وآمنة | Al Bayan `[تحقق]` |
| Pillar: culture of distinguished service | ثقافة الخدمة المتميزة | Al Bayan `[تحقق]` |
| Pillar: participatory design | التصميم التشاركي | Al Bayan `[تحقق]` |
| Pillar: efficiency of services and systems | كفاءة الخدمة والأنظمة | Al Bayan `[تحقق]` |
| Data requested once | طلب البيانات مرة واحدة | Al Bayan `[تحقق]` |
| One-time Data Provision (Charter principle) | (Arabic official term not retrieved) `[تحقق]` | [u.ae Promise](https://u.ae/en/about-the-uae/digital-uae/regulatory-framework/the-uae-promise) |

**Computable criteria**

The Code's own metrics are not public `[تحقق]`. The proxies below follow directly from its policies and pillars:

| Pillar / policy | Proxy metric the engine can compute |
|---|---|
| Data sharing (once-only) | Share of data fields in a service that the customer types in although an authoritative record exists elsewhere (target 0). |
| Digital records as official source | Share of service decisions that read core data from the designated digital record rather than from an uploaded copy. |
| Simpler, easier, faster | Steps, documents and end-to-end time per service (see A4). |
| Consistency across channels | Variance of steps, time and outcome for the same service across channels. |
| Efficiency of services and systems | Cost per transaction; uptime; automated share of steps. |
| 50% agentic AI | Share of in-scope operations or services executed by agentic AI, with the oversight level recorded (see B6). |

**Engine implications**

1. **The Code is the master federal reference.** Because it replaces scattered frameworks, the engine's rule catalogue should be keyed to the Code's pillars. A single mapping table can then align other frameworks to it (Star Rating, Abu Dhabi model, GDS). Until the text is published, pillar IDs stay provisional `[تحقق]`.
2. **Ask-once is policy, not an option.** The Data Sharing Policy makes requesting data once an official principle. The engine must flag every requirement that duplicates government-held data as a default "eliminate" candidate.
3. **Provenance on every record.** The Digital Records Policy implies the engine should store, for each data element, its authoritative source record and its quality status.
4. **Report the agentic share.** The 50% target means the engine needs a per-task automation-mode field and a portfolio percentage computed from it.

---

### A3. Government Services Development Guide 2.0 (دليل تطوير الخدمات الحكومية 2.0)

**Essence**

- A federal guide (May 2023), also titled "The Emirati Way in Designing Government Services" and referred to as "Services 2.0". It is published on the government portal in English and Arabic:
  - [English PDF](https://government.ae/-/media/Documents-2nd-half-2023/Goverment-Services-Development-Guide-20pdf.pdf);
  - [Arabic PDF](https://u.ae/-/media/Documents-2nd-half-2023/Goverment-Services-Development-Guide-20pdf--Arabic.pdf).

  Both PDFs could not be fetched directly during this research (certificate and 404 errors). The content below comes from search excerpts of the PDF `[تحقق]`.
- **Structure.** The guide is organised around service *types* and design *principles*. It does not present a staged methodology. No formal stage or phase model was found, so treat "stages" as `[تحقق]`. The table of contents covers context, Services 2.0, six focus areas, six design principles, and chapters on personalisation, simplicity, inclusivity, agility, efficiency and automation.
- **Five service types:**
  - digital services (designed to be delivered digitally first);
  - proactive services;
  - service bundles (interconnected services covering a life stage);
  - intuitive services (user-centred and effortless);
  - conversational services (NLP-based support and automation of routine tasks).

  Source: search excerpts of the English PDF `[تحقق]`.
- **Six design principles:** Hyper-Personalisation, Simplicity, Inclusivity, Agility, Efficiency, Real-Automation. The guide also endorses an "Ask once" policy `[تحقق]`.
- **Six focus areas.** Only partly visible: growth mindset, taking ownership, thinking big `[تحقق]`.
- **Related official page.** It defines a proactive service as one that anticipates needs from life events using data the government already holds. It lists bundles such as Manzili (18 housing services across 24 entities) and Bait Amer (approval steps cut from 14 to 3). Source: [u.ae — proactive services and lifecycle approach](https://u.ae/en/about-the-uae/digital-uae/digital-transformation/safe-and-convenient-digital-experience/proactive-services-and-lifecycle-approach).

**Key concepts**

| Concept (EN) | Arabic term | Source / status |
|---|---|---|
| Government Services Development Guide 2.0 | دليل تطوير الخدمات الحكومية 2.0 | Request term; Arabic PDF title `[تحقق]` |
| Focus areas (6) | محاور التركيز | Arabic PDF excerpt `[تحقق]` |
| Design principles (6) | مبادئ التصميم | Arabic PDF excerpt `[تحقق]` |
| Proactive services | الخدمات الاستباقية | Arabic PDF excerpt `[تحقق]` |
| Service bundles | باقات الخدمة | Arabic PDF excerpt `[تحقق]` |
| Digital / intuitive / conversational services | الرقمية / البديهية / المحادثة | Arabic PDF excerpt `[تحقق]` |

**Computable criteria**

| Principle or type | Engine-computable test |
|---|---|
| Digital-first | Boolean per service: can it be completed end-to-end on a digital channel? Reuse the EU "fully online" four-part test from B4. |
| Proactive | Share of transactions the government starts from a trigger event, compared with those the customer starts. |
| Bundle | For a life event: number of entities, visits, steps and documents before and after bundling (Bait Amer: 14 → 3 steps). |
| Simplicity | Steps, documents and decision points per service. |
| Real-Automation | Share of steps with no human touch (straight-through processing rate). |
| Ask once | Count of data items requested more than once across the bundle. |

**Engine implications**

1. **Tag the service type.** The engine's service model needs a `service_type` facet (digital, proactive, bundle, intuitive, conversational). Each type then gets its own target state.
2. **Bundles need life events.** A bundle cannot be modelled without a life-event entity that links services across entities (see B5).
3. **Use the guide as a design checklist, not a pipeline.** Because no staged methodology was confirmed, borrow stages from GDS (discovery → alpha → beta → live) and from the Lean or BPR cycle.

---

### A4. Abu Dhabi effortless customer experience (برنامج أبوظبي لتجربة متعاملين بلا جهد)

**Essence**

- The Abu Dhabi Program for Effortless Customer Experience was launched in March 2022 and is run by the Department of Government Enablement (DGE). Source: [DGE case study, 1st ed. 2024](https://dge.gov.ae/-/media/sites/dge/cx/publications/documents/adcx-case-study-en-2.ashx); [programme page](https://www.abudhabi.gov.ae/en/programmes/abu-dhabi-program-for-effortless-customer-experience).
- **How effort is defined.** The DGE case study defines effortlessness as both of these:
  - **perceived effort:** the effort the customer rates for themselves;
  - **calculated effort:** effort computed from four components: (1) service speed, (2) ease of use (number of steps and number of documents), (3) ease of access, and (4) staff professionalism.

  Source: [DGE case study](https://dge.gov.ae/-/media/sites/dge/cx/publications/documents/adcx-case-study-en-2.ashx).
- **Two principles.** Customer Empowerment means maximising self-service and reducing the need to contact or visit. Customer Support means full support from trained staff when contact is needed. Source: same.
- **Five strategic thrusts:**
  1. CX policy and guide;
  2. yearly priority-setting from a service catalogue covering digital and non-digital channels;
  3. a design lab;
  4. capability building (6,000+ staff assessed, producing a staff professionalism index);
  5. measurement, including the **CX Effortless Index**, which quantifies CX practice in a single number.

  Source: same.
- **Maturity model.** The four dimensions are CX direction, design, development and delivery, developed with the International Foundation for Customer Experience in Government. The maturity assessment follows internal assessment by 2–4 assessors plus a senior assessor, then external validation, then action planning. Source: same.
- **Delivery streams:**
  - Minilabs improve single services (22 in wave 1).
  - Bootcamps improve life moments (starting a family, starting a business, moving to Abu Dhabi, losing a loved one).
  - Target: launch improvements within 100 days of sign-off.

  Source: same.
- **Pilot results:**
  - Parking permit: −66% service time, −60% documents, −56.5% customer effort, +11.4% satisfaction.
  - Social support: −33% time, −67.6% effort, +12.2% satisfaction.
  - Economic name reservation: journey drop-outs and returned applications were eliminated in the prototype.

  Source: same.
- **Strategic ambition.** Raise government service maturity by 50% and achieve AED 200m efficiency savings. Source: same.
- **The programme page** names a measurement model focused on the Customer Effort Score (CES) ([abudhabi.gov.ae](https://www.abudhabi.gov.ae/en/programmes/abu-dhabi-program-for-effortless-customer-experience)). The CES question wording and scale, for example 1–5 or 1–7, were not found in an official source `[تحقق]`.
- **The guide itself.** The DGE "Effortless Customer Experience Guide" page returned 404 during this research. Its text is therefore `[تحقق]` ([DGE link](https://dge.gov.ae/en/what-we-do/cx-affairs/publications/effortless-guide-en)).
- **Secondary report.** GovInsider describes an "effort index score" covering speed, ease of use and ease of access, and touchpoint reductions such as customs 16 → 9 and professional certification 18 → 7 ([GovInsider](https://govinsider.asia/intl-en/article/how-abu-dhabi-is-eliminating-government-sludge), secondary).

**Key concepts**

| Concept (EN) | Arabic term | Source / status |
|---|---|---|
| Abu Dhabi Program for Effortless Customer Experience | برنامج أبوظبي لتجربة متعاملين بلا جهد | [Abu Dhabi Media Office (ar)](https://www.mediaoffice.abudhabi/ar/government-affairs/khaled-bin-mohamed-bin-zayed-launches-abu-dhabi-program-for-effortless-customer-experience/) |
| Customer Effort Score / index | مؤشر جهد المتعامل | Arabic press summary `[تحقق]` |
| CX Effortless Index | مؤشر خدمة المتعاملين بلا جهد | Arabic press summary `[تحقق]` |
| Effort components: speed, ease of use, ease of access, staff professionalism | (Arabic text of the case study not machine-readable) `[تحقق]` | [DGE case study (ar)](https://www.dge.gov.ae/-/media/sites/dge/cx/publications/documents/adcx-case-study-ar.ashx) |
| Life moments (bootcamps) | (not retrieved) `[تحقق]` | DGE case study |

**Computable criteria**

**Calculated effort vector (per service, per channel):**

- `t_service`: end-to-end elapsed time;
- `n_steps`: number of customer-facing steps;
- `n_docs`: number of documents required;
- `access`: number of channels on which the service can be completed, number of physical visits, and hours of availability;
- `staff_prof`: a staff professionalism score, from the competency-framework assessment.

**Perceived effort.** A CES survey score per transaction. The scale is `[تحقق]`, so store it as raw score plus scale metadata.

**Effort reduction %.** Computed per component and for the composite, as (baseline − current) ÷ baseline. The pilot evidence reports exactly this form, for example −56.5% customer effort.

**Journey quality** (from the pilot measures):

- drop-out rate;
- returned-application rate;
- touchpoint count.

**Engine implications**

1. **Keep two effort tracks.** Store calculated effort and perceived effort (CES) as separate measures, and never merge them silently. The official definition has both.
2. **Make the vector computable from the process model.** Steps and documents come straight from the blueprint; time comes from event logs. This makes the "calculated effort" vector computable from the same model the zeroing engine edits.
3. **Prioritise yearly from a catalogue.** Priority-setting runs yearly from a service catalogue. The engine needs a ranking function over the catalogue, for example effort × volume × strategic weight.
4. **Two work-item types.** Support "single-service minilab" and "life-moment bootcamp", each with a 100-day launch clock.

---

### A5. Global Star Rating System for Services (نظام النجوم العالمي لتصنيف الخدمات)

**Essence**

- A UAE federal system launched in 2011 that rates service channels from **2 to 7 stars**. It combines independent evaluation with customer ratings. Since 2019 it covers service centres, call centres, websites and apps. Channels are evaluated every two years, and a significant change in quality can trigger an earlier re-review.
- **Evaluation methods:**
  - customer satisfaction surveys;
  - mystery shoppers;
  - a site visit;
  - review of submitted evidence;
  - staff interviews.

  Each channel receives a report with its rating, strengths and improvement opportunities.
- Source for both points: [u.ae — Global Star Rating System](https://u.ae/en/about-the-uae/uae-competitiveness/steps-to-enhance-government-performance/global-star-rating-system-for-services); Arabic: [u.ae/ar](https://u.ae/ar/about-the-uae/uae-competitiveness/steps-to-enhance-government-performance/global-star-rating-system-for-services).
- **Pillars (news source).** Press coverage lists 8 pillars, refined into 35 sub-pillars and 233 criteria `[تحقق]` ([Khaleej Times](https://www.khaleejtimes.com/business/tech/how-technology-is-delivering-7-star-government-service-under-the-global-star-rating-system-in-the-ua)). The pillars are:
  - Strategic Alignment;
  - Customer Focus;
  - Services;
  - Service Delivery Channels;
  - Customer Experience;
  - Service Efficiency and Innovation;
  - People Empowerment;
  - Technology Integration.

  Zayed University words one pillar as "service efficiency and creativity" ([ZU](https://www.zu.ac.ae/main/en/support/gssr-rating)). Exact weights are not public `[تحقق]`.
- **2026 cycle.** Results were approved in November 2026. The Fujairah Traffic and Licensing Centre (Ministry of Interior) became the first channel ever to reach 7 stars ([WAM](https://www.wam.ae/en/article/c334762-mohammed-bin-rashid-approves-results-2026-global)).

**Key concepts**

| Concept (EN) | Arabic term | Source / status |
|---|---|---|
| Global Star Rating System for Services | نظام النجوم العالمي لتصنيف الخدمات | [u.ae/ar](https://u.ae/ar/about-the-uae/uae-competitiveness/steps-to-enhance-government-performance/global-star-rating-system-for-services) |
| Mystery shopper | المتسوق السري | common official usage `[تحقق]` |
| 8 pillars (list above) | (official Arabic pillar names not retrieved) `[تحقق]` | Khaleej Times |

**Computable criteria**

- Star level from 2 to 7 per channel, stored as an external assessment result with a cycle date (every two years).
- Channel-level inputs the engine already holds:
  - satisfaction;
  - steps, time and documents per channel;
  - consistency across channels;
  - digital availability.
- An internal "star-readiness" proxy that maps engine metrics to the 8 pillars. This is an internal heuristic only, not the official score.

**Engine implications**

1. **The channel is a unit of measure.** Star Rating evaluates channels, not processes. The engine must keep metrics per channel as well as per service, so a channel's results can be traced to the processes behind it.
2. **Package evidence for assessors.** Ratings depend on evidence review, so the engine should export an evidence package: baseline, redesign, before/after metrics and customer feedback.

---

### A6. Abu Dhabi Government Performance and Excellence Model 2026 (منظومة أبوظبي للأداء والتميز الحكومي 2026)

**Edition status.** A 2026 edition is public. The official guide is titled "The Abu Dhabi Government Performance and Excellence Model — 2026 — Version 2" ([EN PDF](https://www.abudhabi.gov.ae/-/media/sites/adgov/programmes/adaep-2/adaep-guide---en.ashx); [AR PDF](https://www.abudhabi.gov.ae/-/media/sites/adgov/programmes/adaep-2/adaep-guide---ar.ashx); [programme page](https://abudhabi.gov.ae/en/programmes/adaep)). It underpins the Abu Dhabi Award for Excellence in Government Performance, whose new model was launched on 9 April 2026 ([Abu Dhabi Media Office](https://www.mediaoffice.abudhabi/en/government-affairs/under-the-patronage-of-khaled-bin-mohamed-bin-zayed-abu-dhabi-government-launches-a-new-model-for-the-abu-dhabi-award-for-excellence-in-government-performance/)).

**Terminology note.** The official English text says **"drivers"**, not "engines". The Arabic terms below were read from the official Arabic PDF by glyph-level decoding in T-105 (the reference pack `config/framework_packs/adaep-model-2026-v2/`): المحركات، المسرعات، النتائج. Where the Arabic PDF uses two spellings for one title, the pack takes the criterion's own heading page and lists the other spelling in its manifest.

**Essence (all from the official EN guide)**

- **Three pillars:** Drivers, Accelerators, Outcomes.
- **11 drivers of public value**, in two areas of focus:
  - **Vision Realisation** (five criteria):
    - 1.1 Human-Centric Strategy;
    - 1.2 Future Readiness and Strategic Alignment;
    - 1.3 Human Capability and HR;
    - 1.4 Digital Capability and Technology;
    - 1.5 Service Delivery.
  - **Operational Excellence** (six criteria):
    - 1.6 Governance;
    - 1.7 Collaboration;
    - 1.8 Organisational Learning;
    - 1.9 Communications;
    - 1.10 Risk Management;
    - 1.11 Financial and Asset Management.
- **Accelerator 2.1, Adaptability and Innovation.** It requires:
  - an innovation management strategy;
  - an innovation management system that runs a balanced portfolio across innovation horizons, covering incremental and radical innovation;
  - an innovation budget;
  - structures that manage the tension between running and changing the organisation;
  - empowered, self-organising teams;
  - learning from weak signals;
  - **leading input metrics as well as lagging output and impact metrics**;
  - a commitment to systematically turn assumptions into knowledge.
- **Outcome 3.1, Sustainable Performance.** Entities consistently deliver outstanding results that meet ambitious targets and compare favourably with benchmarks. As consumers of public resources, they must maximise efficiency and effectiveness.
- **Driver 1.5, Service Delivery.** Of all the drivers, this one speaks most directly to services, simplification and automation. It requires entities to:
  - design services with customers and from trustworthy data;
  - provide services *proactively* across multiple channels;
  - include people of determination and people with low digital literacy;
  - monitor performance, satisfaction and delivery *speed*.

  It also explicitly requires streamlining processes and investing in digital infrastructure to **minimise bureaucracy and reduce waiting times**, and partnering with other entities for integrated, effortless services. The glossary defines "Effortless Services" as services designed to be as easy and frictionless as possible.
- **Driver 1.4, Digital Capability and Technology.** It asks entities to:
  - integrate digital technologies into processes to **automate tasks** and enhance decision-making;
  - measure the impact of technology investment on service delivery and satisfaction;
  - address algorithmic bias.

  It requires algorithmic fairness, robust cybersecurity and data analytics.
- **AI in the assessment itself.** The programme page says the assessment examines how entities embed AI towards an "AI-native government". Three AI tools support the jury (AI Consultant, AI Juror, AI Grand Jury Assistant), and human experts keep the final decision ([programme page](https://abudhabi.gov.ae/en/programmes/adaep)).

**Scorecard (official).** There are nine attributes in a Plan–Implement–Check–Improve–Outcomes logic:

- A: the plan is based on stakeholder requirements, best practice, foresight and the ecosystem;
- B: the plan is aligned with mandate and strategy;
- C: the plan is rolled out systematically;
- D: suitable metrics are in place;
- E: metrics provide relevant, timely, trustworthy data;
- F: data drives learning and improvement;
- G: ambitious targets are met and are attributable to plans;
- H: performance is sustainably high or improving;
- I: performance compares favourably with benchmarks.

Each attribute is rated on a coverage scale: None, Some (1–24), Many (25–49), Most (50–84), All (85–100). Both the Arabic and the English scorecard print "-10" in the None column, and the Arabic scorecard prints All as "84 to 100" where the English prints "85 to 100". The T-105 pack encodes None as 0–0 and All as 85–100 (the only non-overlapping reading) and marks both for owner confirmation. The guide states: "The score for A caps those for B and C." Likewise, D caps E, F, G, H and I.

**Key concepts**

| Concept (EN, official) | Arabic term | Source / status |
|---|---|---|
| Abu Dhabi Government Performance and Excellence Model 2026 | منظومة أبوظبي للأداء والتميز الحكومي 2026، الإصدار الثاني | Arabic PDF title (T-105) |
| Drivers (11) | المحركات | Arabic PDF (T-105) |
| Accelerators; 2.1 Adaptability and Innovation | المسرعات؛ 2.1 التكيّف والابتكار | Arabic PDF (T-105) |
| Outcomes; 3.1 Sustainable Performance | النتائج؛ 3.1 الأداء المستدام (heading page; contents page: استدامة الأداء) | Arabic PDF (T-105) |
| Vision Realisation / Operational Excellence | تحقيق الرؤية / التميز التشغيلي | Arabic PDF (T-105) |
| Abu Dhabi Award for Excellence in Government Performance | جائزة أبوظبي للأداء الحكومي المتميز | [Media Office (ar)](https://www.mediaoffice.abudhabi/ar/government-affairs/under-the-patronage-of-khaled-bin-mohamed-bin-zayed-abu-dhabi-government-launches-a-new-model-for-the-abu-dhabi-award-for-excellence-in-government-performance/) |

**Computable criteria**

- The scorecard is directly implementable. For each initiative or driver, compute coverage % for each attribute A–I and band it as None, Some, Many, Most or All. Then apply the caps: `B,C ≤ A` and `E..I ≤ D`.
- Accelerator: the innovation portfolio's balance across horizons, and the ratio of leading input metrics to lagging output and impact metrics.
- Sustainable Performance (attribute H): a trend test that metrics are sustained or improving over at least N periods, with N `[تحقق]`. Attribute I: a benchmark comparison.

**Engine implications**

1. **The engine is a "Check" instrument.** Attributes D, E and F reward suitable, trustworthy metrics that are actually used for improvement. The engine's metric layer directly raises the cap on E–I, so data quality, timeliness and lineage are scoring features, not just nice-to-haves.
2. **Make "Outcomes" provable.** Attribute G needs performance that can be attributed to implemented plans. The engine must link every metric change to the redesign or automation change that caused it (change → metric causality log).
3. **Run each redesign as an experiment.** The accelerator rewards converting assumptions into knowledge, so each redesign should carry a hypothesis, a metric and a result.
4. **Build fairness into automation choice.** Algorithmic fairness and bias controls (driver 1.4) belong in the automation-mode selector (B6).

---

## Part B — Global references

### B1. Business Process Reengineering (Hammer and Champy)

**Essence**

- Hammer's 1990 HBR article "Reengineering Work: Don't Automate, Obliterate" argued that IT had disappointed because it was used to automate existing, deficient processes. Work that adds no customer value should be removed, not sped up. Source: [HBR](https://hbr.org/1990/07/reengineering-work-dont-automate-obliterate); article text copy: [NTNU-hosted PDF](https://folk.idi.ntnu.no/thomasos/paper/hammer_reengineering.pdf).
- Hammer and Champy's 1993 book defines BPR as fundamental rethinking and radical redesign of processes for dramatic improvement in cost, quality, service and speed. Source: secondary summary, [Wikipedia — BPR](https://en.wikipedia.org/wiki/Business_process_re-engineering) `[تحقق]` against the book.
- Hammer later acknowledged that the movement neglected the human side of change ([Computerworld](https://www.computerworld.com/article/1726087/reengineering-revisited.html), secondary).

**Hammer's seven redesign principles (1990, confirmed from the article text)**

| # | Principle | Engine-computable test |
|---|---|---|
| 1 | Organise around outcomes, not tasks | Number of handoffs between roles per case (target: minimise; ideally one case owner). |
| 2 | Have those who use the output perform the process | Share of steps where the requester or consumer of the output must wait for a separate unit. |
| 3 | Subsume information-processing work into the real work that produces the information | Count of steps that only re-key, reconcile or verify data produced elsewhere. |
| 4 | Treat geographically dispersed resources as though centralised | Number of entities or branches holding duplicate copies of the same function or data. |
| 5 | Link parallel activities instead of integrating their results | Count of late-stage integration or rework loops between parallel branches. |
| 6 | Put the decision point where the work is performed; build control into the process | Number of separate approval or inspection steps that a rule or embedded control could replace. |
| 7 | Capture information once and at the source | Number of times the same data element is entered across the process (target 1). |

**Arabic term.** إعادة هندسة الإجراءات / العمليات is common usage. No official UAE text defining the term was retrieved `[تحقق]`.

**Engine implications**

1. **"Obliterate before automate" is a hard ordering rule.** The engine must run elimination and redesign tests *before* it proposes any automation mode for a step. A step that fails principles 3, 6 or 7 should be scheduled for removal, not for RPA.
2. **Principle 7 is the same rule found elsewhere.** It is the once-only principle (B4) and the UAE ask-once policy (A2, A3), so one validator can serve all three.

---

### B2. Service design: service blueprint, GDS Service Standard, GDS Service Manual

**Essence: service blueprint**

- A blueprint maps five layers: customer actions, frontstage actions, backstage actions, processes, and evidence.
- Three lines separate the layers:
  - the line of interaction (customer ↔ organisation);
  - the line of visibility (seen ↔ hidden);
  - the line of internal interaction (contact staff ↔ support).
- Recommended additions are time, metrics such as time and cost, governing regulations and policies, and emotion.
- Source: [Nielsen Norman Group, Gibbons 2017](https://nngroup.com/articles/service-blueprints-definition/). The method originates in Shostack's 1984 HBR article ([Adaptive Path guide](https://dga.or.th/upload/download/file_26e487aea69af163911dc4f6e6b8abd4.pdf), secondary).

**Essence: GDS Service Standard.** The Standard has 14 points. Source: [GOV.UK Service Standard](https://www.gov.uk/service-manual/service-standard).

1. Understand users and their needs.
2. "Solve a whole problem for users".
3. Provide a joined up experience across all channels.
4. Make the service simple to use.
5. Make sure everyone can use the service.
6. Have a multidisciplinary team.
7. Use agile ways of working.
8. Iterate and improve frequently.
9. Create a secure service that protects users' privacy.
10. Define what success looks like and publish performance data.
11. Choose the right tools and technology.
12. Make new source code open.
13. Use and contribute to open standards, common components and patterns.
14. Operate a reliable service.

**Essence: GDS Service Manual**

- Phases are discovery, alpha, beta, live and retirement ([GOV.UK agile delivery](https://www.gov.uk/service-manual/agile-delivery)).
- Services must publish 4 mandatory KPIs: cost per transaction, user satisfaction, completion rate and digital take-up ([GOV.UK — data you must publish](https://www.gov.uk/service-manual/measuring-success/data-you-must-publish)).
  - **Completion rate:** digital transactions completed as a percentage of those started, measured monthly. Users who drop out at an eligibility check do not count as starts ([GOV.UK — completion rate](https://www.gov.uk/service-manual/measurement/completion-rate)).
  - **Digital take-up:** completed digital transactions as a percentage of all transactions across all channels, measured from public beta onwards ([GOV.UK — digital take-up](https://www.gov.uk/service-manual/measuring-success/measuring-digital-take-up)).

**Key concepts**

| Concept (EN) | Arabic term | Status |
|---|---|---|
| Service blueprint | مخطط الخدمة | common usage `[تحقق]` |
| Line of visibility | خط الرؤية | common usage `[تحقق]` |
| Completion rate / digital take-up / cost per transaction / user satisfaction | معدل الإنجاز / الاستخدام الرقمي / تكلفة المعاملة / رضا المستخدم | common usage `[تحقق]` |

**Computable criteria**

- `completion_rate = completed_digital / started_digital`, excluding eligibility-check drop-outs, monthly.
- `digital_take_up = completed_digital / completed_all_channels`.
- `cost_per_transaction = total_cost / transactions`.
- `user_satisfaction`: the share of positive responses.
- Blueprint-derived counts:
  - frontstage steps;
  - backstage steps;
  - support-process dependencies;
  - steps governed by a named regulation (each regulation link should become a reference to a legal basis).
- "Whole problem" test (point 2): the number of separate services or entities a user must deal with to achieve one goal.

**Engine implications**

1. **The blueprint is the canonical model.** The engine's process model should be a blueprint with lanes for customer, frontstage, backstage and support. Steps above the line of visibility drive customer effort (A4); steps below drive cost and time. Each step carries time, cost and a policy reference, so the engine can test whether a step has a legal basis.
2. **Adopt the four GDS KPIs as the baseline metric set.** They are well defined and auditable, and they align with the UAE "efficiency" and "digital-first" pillars.
3. **Gate changes by phase.** Use discovery → alpha → beta → live as the lifecycle for each redesign, with an assessment at each transition.

---

### B3. Lean Government: TIMWOODS and value-stream mapping

**Essence**

- **TIMWOODS** names eight wastes: Transport, Inventory, Motion, Waiting, Over-production, Over-processing, Defects, and Skills (under-use of people). Waste is treated as a symptom.
- **Toolkit method:**
  1. Map the process.
  2. Ask about each waste category.
  3. Colour-code each step as value-adding or not.
  4. Ask why each waste exists.
  5. Agree actions.
  6. Then prevent waste in new designs.
- Source: [Improvement Cymru (NHS Wales) TIMWOODS toolkit](https://performanceandimprovement.nhs.wales/functions/quality-safety-and-improvement/improvement-cymru/improvement-cymru-academy/resource-library/academy-toolkit-guides/timwoods-toolkit/).
- **Value-stream mapping metrics used by US state and federal Lean programmes:**
  - **Lead time (LT):** total elapsed time, including waiting.
  - **Process time (PT):** hands-on, value-adding time.
  - **Activity ratio:** AR = PT ÷ LT × 100.
  - **Percent Complete and Accurate (%C&A):** at each step, the share of incoming work that needs no correction. The per-step values are multiplied to give a rolled %C&A.
- Sources: [US EPA Lean metrics checklist](https://www.epa.gov/sites/default/files/2017-11/lean_metrics_checklist.docx); [Connecticut Lean metrics guide](https://portal.ct.gov/-/media/OPM/LeanCTMetricsGuidepdf.pdf?la=en); [Washington State Results WA](https://results.wa.gov/sites/default/files/Mapping%20Your%20Path_Eden%20Teachout_FINAL.pdf). Vermont's state Lean guidebook also counts steps, handoffs, loops and delays ([Vermont AOT](https://vtrans.vermont.gov/sites/aot/files/performance/Lean%20Facilitation%20Guidebook%20May%202017%20%28Original%29.pdf), seen via search only).

**Key concepts**

| Waste (EN) | Public-service example (engine signal) | Arabic term |
|---|---|---|
| Transport | Files or cases moved between units or entities | النقل `[تحقق]` |
| Inventory | Queued or backlogged applications | المخزون `[تحقق]` |
| Motion | Staff switching systems or searching | الحركة `[تحقق]` |
| Waiting | Idle time between steps | الانتظار `[تحقق]` |
| Over-production | Certificates or reports produced that no one uses | الإنتاج الزائد `[تحقق]` |
| Over-processing | Extra approvals, signatures, re-verification | المعالجة الزائدة `[تحقق]` |
| Defects | Returned or incomplete applications, rework | العيوب `[تحقق]` |
| Skills | Qualified staff doing clerical re-keying | المهارات غير المستغلة `[تحقق]` |

No official UAE Arabic Lean glossary was found, so all Arabic waste terms are `[تحقق]`.

**Computable criteria**

- `AR = Σ PT ÷ LT`. A low AR means waiting dominates. Public-sector examples often show single-digit percentages; for example, the Karen Martin material cited by the sources shows 2.9% → 6.3%.
- `rolled_%C&A = Π (%C&A_i)`. This connects directly to the "returned applications" measure in A4.
- Per-step waste label (one or more of the 8 wastes), with value-adding and non-value-adding status.
- Counts of handoffs, loops and decision points.

**Engine implications**

1. **Process-mine for VSM metrics.** Derive LT and PT from event-log timestamps, and %C&A from return and rework events. This gives an objective "before" picture without workshops.
2. **Each waste label maps to a default action.** For example:
   - Over-processing → test whether the approval can be removed or replaced by a rule (Hammer principle 6).
   - Defects → add validation at the source (Hammer principle 7).
   - Waiting → parallelise the work or move to straight-through processing.

---

### B4. Once-Only Principle: EU Single Digital Gateway, OOTS and TOOP

**Essence**

- **SDG Regulation (EU) 2018/1724** ([EUR-Lex consolidated](https://eur-lex.europa.eu/eli/reg/2018/1724/2026-05-20/eng)):
  - **Article 6** requires the Annex II procedures to be available fully online. A procedure is "fully online" when (a) identification, information, evidence, signature and final submission can all be done electronically and remotely; (b) users get an automatic acknowledgement of receipt; (c) the output is delivered electronically; and (d) users are notified electronically on completion. In-person appearance is allowed only exceptionally, for public security, public health or fraud prevention, and must be kept to what is strictly necessary ([Art. 6](https://www.legislation.gov.uk/eur/2018/1724/article/6)).
  - Annex II lists 21 procedures, which had to be online by 12 December 2023 ([EUR-Lex summary](https://eur-lex.europa.eu/EN/legal-content/summary/the-single-digital-gateway.html)).
- **Article 14, the technical system** ([Art. 14](https://www.legislation.gov.uk/eur/2018/1724/article/14)):
  - Evidence is exchanged only at the user's explicit request, which must be "explicit, freely given, specific, informed and unambiguous", unless law provides otherwise.
  - The user can preview the evidence and decide whether to proceed.
  - Data minimisation applies: evidence is used only for the procedure it was requested for.
  - Exchanged evidence is deemed authentic.
- **OOTS** is the EU infrastructure for cross-border evidence exchange between authorities:
  - its common services went live in December 2023;
  - Implementing Regulation (EU) 2022/1463 sets its specifications;
  - it covers 25 key procedures and 60 key evidence types;
  - more than 1,000 public authorities are connecting.

  Source: [European Commission — About OOTS](https://ec.europa.eu/digital-building-blocks/wikis/display/OOTS/About+OOTS); [Implementing Reg. 2022/1463](https://eur-lex.europa.eu/eli/reg/2022/1463/oj).
- **TOOP (The Once-Only Principle Project)** was a Horizon 2020 project started in 2017 with 51 organisations. It piloted a federated cross-border architecture, with the first cross-border exchange in July 2018, and it informed the OOTS design. Sources: [CORDIS 737460](https://cordis.europa.eu/project/id/737460); [Springer open-access book, 2021](https://link.springer.com/book/10.1007/978-3-030-79851-2). Budget and end-date details came via search summaries `[تحقق]`.

**Key concepts**

| Concept (EN) | Arabic term | Status |
|---|---|---|
| Once-only principle | مبدأ "المرة الواحدة" / طلب البيانات مرة واحدة | UAE ask-once wording from Al Bayan `[تحقق]` |
| Evidence (in the SDG sense) | دليل / مستند إثبات | `[تحقق]` |
| Explicit request; preview | طلب صريح؛ معاينة | `[تحقق]` |
| Government Service Bus (UAE) | الرابط الحكومي للخدمات | Referenced via u.ae search results `[تحقق]` |

**Computable criteria**

- **Fully-online score per service.** Four booleans, one each for Art. 6(2)(a) to (d). In-person steps are allowed only with a recorded justification of public security, public health or fraud.
- **Once-only compliance.** For each requirement, record whether the evidence is held by a government authority. If it is, the requirement should be fetched rather than uploaded. Once-only rate = fetched evidence ÷ (fetched + customer-uploaded evidence that government already holds).
- **Consent and preview controls.** A boolean per evidence exchange: explicit request captured, preview offered, and purpose-limitation tag set.

**Engine implications**

1. **The evidence broker is a core module.** The engine needs a catalogue of evidence types mapped to their authoritative providers, which is a UAE-local analogue of the OOTS data services directory `[تحقق]` for UAE equivalents. Without it, "remove requirement" cannot be safely recommended.
2. **Embed the legal guardrails.** Explicit request, preview, purpose limitation and minimisation should be built into the workflow. This also satisfies the UAE Data Sharing Policy's privacy and security safeguards (A2).
3. **Use the in-person exception as an audit rule.** Any step that needs physical presence must carry a justification code from a closed list.

---

### B5. Proactive and invisible services: Estonia, life events, OECD DGPF

**Essence**

- **Estonia.** Proactive or event services bundle the services linked to one life or business event into a single service. They are usually delivered jointly by several institutions through eesti.ee, with one coordinating owner. Personalised event services require user consent.
  - Life events delivered include: marriage, having a baby, the defence obligation, settling in Estonia, death of a loved one, divorce, retiring, name change, and others.
  - Business events include establishing a company, funding, licences and employee operations.
  - In 2025 there were about 478,000 visits; "My pension" was the top service.
  - Source: [RIA — proactive government services](https://ria.ee/en/state-information-system/personal-services/proactive-government-services).
- **Cautionary audit.** In 2024 Estonia's National Audit Office found that, against a goal of 7 operational proactive services by 2020 and more than EUR 11m spent, only information services for 5 life events were finished. The causes it identified were:
  - underestimated multi-agency coordination;
  - unforeseen legal obstacles, including which proactive services can run without consent and how data may be processed;
  - no cost estimate.

  It recommended precise objectives, targeted legal amendments and a cooperation model that includes service owners. Source: [Riigikontroll, 19 Sep 2024](https://www.riigikontroll.ee/en/news/digital-event-services-have-so-far-failed-reach-promised-level).
- **OECD Digital Government Policy Framework (2020)** has six dimensions: digital by design, data-driven public sector, government as a platform, open by default, user-driven, and proactiveness ([OECD DGPF](https://www.oecd.org/en/publications/the-oecd-digital-government-policy-framework_f64fed2a-en.html)).
  - Proactiveness means anticipating needs and responding rapidly without cumbersome data and service processes. The 2025 index adds "without formal user requests", often using AI.
  - The Digital Government Index scores each dimension from 0 to 1. In 2025 the OECD average for proactiveness was 0.57, among the lowest dimensions. Korea scored 0.93 and Estonia 0.87.
  - Source: [OECD Government at a Glance 2025 — DGI](https://www.oecd.org/en/publications/government-at-a-glance-2025_0efd0bcd-en/full-report/digital-government-index_1edec44e.html); [DGI methodology](https://www.oecd.org/en/publications/government-at-a-glance-2025_0efd0bcd-en/full-report/methodology-for-the-oecd-digital-government-index_e48d5180.html).
- **UAE alignment.** The UAE defines proactive services through a lifecycle approach (A3). The UAE Strategy for Government Services targeted all digital services becoming proactive ([u.ae](https://u.ae/en/about-the-uae/digital-uae/digital-transformation/safe-and-convenient-digital-experience/proactive-services-and-lifecycle-approach)). Abu Dhabi uses "life moments" bootcamps (A4).

**Key concepts**

| Concept (EN) | Arabic term | Status |
|---|---|---|
| Proactive service | الخدمة الاستباقية | UAE usage (A3) `[تحقق]` |
| Life event / lifecycle approach | الأحداث الحياتية / نهج دورة الحياة | `[تحقق]` |
| Service bundle | باقة خدمات | UAE usage (A3) `[تحقق]` |
| Proactiveness (OECD) | الاستباقية | `[تحقق]` |

**Computable criteria**

**Proactivity level per service.** This is an engine scale for internal use, derived from the definitions above; it is not an official OECD scale:

| Level | Meaning |
|---|---|
| 0 | Reactive: the customer finds the service and applies with full data. |
| 1 | Informed: the government notifies the customer of eligibility. |
| 2 | Pre-filled: the application is pre-populated from government data. |
| 3 | Proactive with consent: the government triggers the service and the customer confirms. |
| 4 | Invisible: the service runs automatically from the event, where the legal basis allows it without consent. |

**Bundle metrics per life event:**

- number of entities involved;
- customer-facing steps;
- documents;
- visits;
- elapsed time;
- share of constituent services that are triggered automatically.

**Engine implications**

1. **Model events as triggers.** The engine needs an event model (birth, marriage, company registration and so on) with a data trigger from the authoritative register, and a consent or legal-basis flag per service. That flag decides the highest proactivity level the service may reach.
2. **Gate on law and coordination.** Estonia's failure modes were coordination and legal basis, not technology. The engine should block a level-3 or level-4 recommendation unless a legal-basis reference and a named service owner are recorded.

---

### B6. Choosing per task between plain automation, RPA and agentic AI

**Essence: sources and their measurable content**

- **UAE federal direction (April 2026).** 50% of federal sectors, services and operations are to move to autonomous agentic AI within two years. Policies, processes and procedures are to be redesigned around AI. Rollout is phased, with performance and impact reviews, under a taskforce. Leaders are assessed on adoption, speed and AI mastery. Source: [UAE Media Office](https://mediaoffice.ae/en/news/2026/april/23-04/mohammed-bin-rashid-chairs-uae-cabinet-meeting).
- **UAE Charter for the Development and Use of AI** (AI Office, 2024) has 12 principles. Source: [u.ae — the Charter](https://u.ae/en/about-the-uae/strategies-initiatives-and-awards/policies/Ai/The-UAE-Charter-for-the-Development-and-Use-of-Artificial-Intelligence); [AI Office PDF](https://ai.gov.ae/wp-content/uploads/2024/07/UAEAI-Methaq-EN2-3.pdf). The principles are:
  1. Strengthening human-machine ties;
  2. Safety;
  3. Algorithmic bias;
  4. Data privacy;
  5. Transparency;
  6. Human oversight;
  7. Governance and accountability;
  8. Technological excellence;
  9. Human commitment;
  10. Peaceful coexistence with AI;
  11. Promoting AI awareness;
  12. Commitment to treaties and applicable laws.

  The Charter is principle-level and sets no numeric thresholds. A legal analysis describes it as non-binding `[تحقق]` ([Pinsent Masons](https://www.pinsentmasons.com/out-law/news/uae-launches-ai-charter-with-focus-on-human-wellbeing)). No AI Office per-task decision matrix was found `[تحقق]`.
- **NIST AI RMF 1.0 (AI 100-1, January 2023)** has four functions: Govern, Map, Measure, Manage. It defines seven trustworthiness characteristics: valid and reliable; safe; secure and resilient; accountable and transparent; explainable and interpretable; privacy-enhanced; fair with harmful bias managed. Sources: [NIST AI RMF](https://www.nist.gov/itl/ai-risk-management-framework); [NIST AIRC — characteristics](https://airc.nist.gov/airmf-resources/airmf/3-sec-characteristics/).
- **OECD.**
  - *Governing with Artificial Intelligence* (2025) groups government-specific AI risks as ethical, operational, exclusion, public-resistance and risks of inaction ([OECD 2025](https://www.oecd.org/en/publications/2025/06/governing-with-artificial-intelligence_398fa287/full-report/how-artificial-intelligence-is-accelerating-the-digital-government-journey_d9552dc7.html)).
  - The OECD Working Group on Agentic AI in Government (blog, 25 Sep 2026; it does not necessarily reflect official OECD views) advises the following:
    - keep agentic actions narrow;
    - safeguards should scale with an agent's permissions and impact;
    - entitlement-affecting actions need legal authority, due process, human approval at key points, durable logs, and the ability to pause, correct or reverse;
    - sensitive actions should be "subject to clear, explicit human consent and approval".
  - It cites Canada's preconditions: clearly defined outcomes, explicit decision boundaries, assigned accountability and testable risks. Source: [OECD.AI blog](https://oecd.ai/en/wonk/governing-with-agentic-ai-when-machines-act-on-governments-behalf).
- **Published decision framework: Canada's Algorithmic Impact Assessment (AIA)** under the Directive on Automated Decision-Making.
  - It has 65 risk questions and 41 mitigation questions. The raw impact score has a maximum of 169 and the mitigation score a maximum of 77.
  - If mitigation is at least 80% of its maximum, the impact score is reduced by 15%.
  - Impact levels: I (0–25%), II (26–50%), III (51–75%), IV (76–100%).
  - Required safeguards scale by level (Appendix C).

  Sources: [Canada.ca — AIA](https://www.canada.ca/en/government/system/digital-government/digital-government-innovations/responsible-use-ai/automated-decision-making/algorithmic-impact-assessment.html); [Directive](https://www.tbs-sct.gc.ca/pol/doc-eng.aspx?id=32592). The claim that levels III and IV require a human final decision comes from a secondary source `[تحقق]` against Appendix C.
- **RPA suitability (government guidance).**
  - Ireland: stable, rules-based processes with agreed steps and no need for human intuition; stable input and output formats; high volume or long execution; useful between applications that cannot otherwise be integrated ([gov.ie RPA](https://www.gov.ie/en/department-of-public-expenditure-infrastructure-public-service-reform-and-digitalisation/publications/robotic-process-automation-rpa), via search excerpt `[تحقق]`).
  - NSW: RPA suits straightforward, repetitive, rule-based tasks needing no cognitive ability, at medium to high volume ([NSW Automation Guide](https://www.digital.nsw.gov.au/delivery/nsw-automation-guide/automation-lifecycle/stage-2-build), via search excerpt `[تحقق]`).

**Proposed per-task decision rule.** This is a synthesis of the sources above for engine design, not an official standard.

**Step 0, apply BPR and Lean first.** If the step fails Hammer principles 3, 6 or 7, or is labelled pure waste, the answer is **ELIMINATE**. Stop.

**Step 1, compute task features:**

| Feature | How measured |
|---|---|
| `rule_determinism` | Share of cases decided by codifiable rules (from decision-log analysis). |
| `input_structure` | Share of inputs that are structured fields or API data versus free text, images or documents. |
| `system_access` | API available / UI-only legacy / none. |
| `volume` | Cases per month. |
| `stability` | Rule or UI changes per year. |
| `exception_rate` | Share of cases that leave the happy path. |
| `judgement_need` | Whether interpretation, summarisation or multi-step planning is needed. |
| `impact_level` | AIA-style level I–IV on rights, finances, health and reversibility. |
| `reversibility` | Whether the action can be undone. |

**Step 2, select the mode:**

| Mode | Select when (all hold) | Oversight |
|---|---|---|
| **Native automation** (API, workflow or rules engine, straight-through processing) | `rule_determinism` high, `input_structure` structured, `system_access = API` | Monitoring; rules documented with legal basis. |
| **RPA** | Rule-based, structured, stable inputs, `system_access = UI-only legacy`, `volume` medium–high, `exception_rate` low | Treat as a bridge: record a target date to replace it with an API. |
| **AI-assisted** (ML or GenAI recommends, a human decides) | `judgement_need` true or input unstructured, *or* `impact_level` ≥ III | Human in the loop; NIST Measure tests for validity and bias. |
| **Agentic AI** (plans and acts across tools) | Multi-step goal with clearly defined outcome, explicit decision boundaries, assigned owner, testable risks; actions narrow; `reversibility` true or human approval before irreversible or entitlement-affecting steps | Scoped permissions, agent identity, durable logs, pause and rollback, explicit consent for submissions and approvals. |

**Key concepts**

| Concept (EN) | Arabic term | Status |
|---|---|---|
| Agentic AI | الذكاء الاصطناعي الوكيلي | UAE press usage `[تحقق]` |
| UAE Charter for the Development and Use of AI | ميثاق تطوير واستخدام الذكاء الاصطناعي في دولة الإمارات | Charter Arabic title `[تحقق]` |
| Human oversight | الإشراف البشري | Charter principle 6 `[تحقق]` |
| Robotic process automation | أتمتة العمليات الروبوتية | common usage `[تحقق]` |

**Engine implications**

1. **The automation mode is a computed field.** Each task gets a mode computed from measurable features, with a stored justification. This makes the UAE's 50% agentic share auditable rather than anecdotal.
2. **Impact level overrides convenience.** A high-impact task is never fully autonomous without a human approval point. This follows the OECD consent and approval guidance and the Charter's human-oversight principle.
3. **RPA is a bridge.** Every RPA choice must record the missing API and a retirement plan, in keeping with Phase 2 "zero digital bureaucracy" and system modernisation (A1).
4. **Record trustworthiness evidence.** Store, per AI or agentic task, evidence for each of the seven NIST characteristics. This also feeds the Abu Dhabi model's algorithmic-fairness requirement (A6).

---

## Part C — Synthesis: reference → engine capability → measurable criterion

| # | Reference | Engine capability | Measurable criterion (computable) |
|---|---|---|---|
| 1 | ZGB Programme (A1) | Baseline and inventory registry (versioned, frozen) | Count of procedures and requirements at baseline; baseline end-to-end time and annual volume per service. |
| 2 | ZGB Programme (A1) | Zeroing ledger and national roll-up | Procedures cancelled or merged; requirements removed; time reduction % (≥ 50% target); customer hours saved = Σ Δt × volume; AED saved. |
| 3 | ZGB Phase 2 (A1) | Digital-bureaucracy scanner | Redundant digital steps; number of apps or portals per journey; system uptime %; inter-entity duplicate requirements. |
| 4 | UAE Code + Data Sharing Policy (A2) | Ask-once validator | Number of fields or documents requested that government already holds (target 0). |
| 5 | UAE Code + Digital Records Policy (A2) | Data provenance registry | Share of decisions reading core data from the designated digital record. |
| 6 | UAE Code — 50% agentic AI (A2, B6) | Automation-mode portfolio tracker | Share of in-scope operations whose computed mode = agentic, by oversight level. |
| 7 | Services 2.0 Guide (A3) | Service-type tagging and target states | Service type (digital, proactive, bundle, intuitive, conversational); straight-through processing rate; ask-once count. |
| 8 | Abu Dhabi Effortless CX (A4) | Effort calculator (two tracks) | Calculated: time, steps, documents, access, staff professionalism. Perceived: CES (scale `[تحقق]`). Effort reduction %. |
| 9 | Abu Dhabi Effortless CX (A4) | Priority ranker and 100-day tracker | Rank = effort × volume × strategic weight; days from sign-off to launch (≤ 100). |
| 10 | Global Star Rating (A5) | Channel metrics and evidence pack | Per-channel satisfaction, time, steps and consistency; star rating (2–7) stored as external result per biennial cycle. |
| 11 | Abu Dhabi Excellence Model 2026 (A6) | PDCA scorecard with caps | Attributes A–I coverage % banded None/Some/Many/Most/All; B,C ≤ A; E–I ≤ D. |
| 12 | Abu Dhabi Excellence Model 2026 (A6) | Change → outcome attribution log | Each metric delta linked to a change record (attribute G); trend sustained over N periods (H) `[تحقق]` for N. |
| 13 | Abu Dhabi accelerator (A6) | Hypothesis and experiment register | Each redesign has a hypothesis, leading metric and lagging metric; ratio of leading to lagging metrics. |
| 14 | BPR — Hammer (B1) | Obliterate-before-automate gate | Handoffs per case; re-keying steps; separate approval steps; data entry count per element (target 1). |
| 15 | Service blueprint (B2) | Canonical blueprint process model | Frontstage and backstage step counts; steps with a policy reference; steps above the line of visibility. |
| 16 | GDS Service Standard and Manual (B2) | KPI module and phase gates | Completion rate; digital take-up; cost per transaction; user satisfaction; phase (discovery, alpha, beta, live). |
| 17 | Lean / TIMWOODS / VSM (B3) | Waste classifier and process-mining metrics | 8-waste label per step; AR = PT ÷ LT; rolled %C&A = Π %C&A_i; loops and handoffs. |
| 18 | EU SDG Art. 6 (B4) | Fully-online checker | 4 booleans (remote submission, auto-acknowledgement, electronic output, electronic completion notice); in-person justification code. |
| 19 | EU SDG Art. 14 / OOTS / TOOP (B4) | Evidence broker and catalogue | Once-only rate = fetched ÷ (fetched + redundant uploads); explicit-request, preview and purpose flags per exchange. |
| 20 | Estonia / OECD proactiveness (B5) | Life-event trigger model | Proactivity level 0–4 (engine scale); entities, steps, documents and time per life event; legal-basis and owner present before level ≥ 3. |
| 21 | Canada AIA / NIST AI RMF / OECD / UAE AI Charter (B6) | Automation-mode selector and risk gate | Task features (determinism, structure, API access, volume, stability, exceptions, judgement, impact I–IV, reversibility) → mode; human approval required at impact ≥ III or irreversible actions; evidence for 7 NIST characteristics. |

## Part D — Open items to verify before ADR lock

| Item | Why it matters | Where to verify |
|---|---|---|
| Full text and standards of the UAE Code for Government Services (A2) | It is the master federal reference; pillar names and IDs are `[تحقق]`. | Cabinet / PMO publication when released; the u.ae policies section. |
| Official ZGB reporting template and cadence (A1) | Defines the engine's roll-up output format. | PMO / Cabinet Office ZGB team. |
| Official ZGB definition and criteria for "unnecessary procedure or requirement" (A1) | Drives the elimination rules. | PMO / Cabinet Office. |
| Services 2.0 Guide full text: stages (if any), Arabic principle names (A3) | Both PDF downloads failed during this research. | u.ae Arabic and English PDFs (manual download). |
| DGE Effortless Guide: CES question and scale, Effortless Index formula (A4) | Needed to compute perceived effort comparably. | DGE CX Affairs publications. |
| Global Star Rating: official pillar wording, weights and Arabic names (A5) | Needed for the readiness mapping. | GSRS assessor guide (official). |
| Abu Dhabi model: the "None" value ("-10" in both PDFs) and the Arabic "All" lower bound (84 vs 85) (A6) | Scoring fidelity; Arabic terms were resolved in T-105. | Owner confirmation with the programme office. |
| UAE AI Office operational guidance for agentic AI in government (B6) | Needed to align the selector with national rules. | ai.gov.ae; the agentic AI taskforce outputs. |
| Canada AIA Appendix C human-decision requirement by level (B6) | Validates the "impact ≥ III → human decides" rule. | TBS Directive, Appendix C. |
