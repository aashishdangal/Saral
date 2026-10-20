# 014b retrieval baseline (k=5)

Scored questions exclude `not-in-corpus` rows (reported separately below).

**The verdicts below are MODEL-JUDGED (planner, 2026-10-20) and NOT human-verified.**
`r` = the chunk helps answer the question; `p` = related but does not answer it; `n` = not relevant.
Phase 1's gate ("50+ federal questions answered correctly with correct citations") requires the
developer's own verification, so treat these as a first pass to correct -- the same stance as
`reviewed_by_developer: false` in `eval/filter_labels.jsonl`. Converting the `r` marks into
`expected_url_substrings` in `eval/questions/smoke.jsonl` is deliberately left to the developer,
because that file is the regression gate step 015 must beat and it should not be set by a model.
Regenerating this report with `--force` erases these marks; git history keeps them.

Limit of "exact": both paths compare 16-bit `halfvec` distances, so the exact path is an exhaustive scan over halfvec distances, not infinite-precision truth.

| group | questions | mean recall@k | rank-1 agree | all-k from 1 doc | hit@k |
|---|---|---|---|---|---|
| all scored | 20 | 100.0% | 20/20 | 2 | unjudged |
| lang en | 6 | 100.0% | 6/6 | 0 | unjudged |
| lang ne | 9 | 100.0% | 9/9 | 2 | unjudged |
| lang rn | 5 | 100.0% | 5/5 | 0 | unjudged |

**q21 (not-in-corpus, excluded from the means above):** top similarity 0.5476, 3 distinct document(s). A weak result here is correct behaviour, not a miss.

Timing: model load 0.00s (cached, model not loaded: every query served from the query-vector cache); total 4.08s.

## q01: राष्ट्रिय परिचयपत्र बनाउन के के कागजात चाहिन्छ?

- lang: ne | service: national_id | expect: answerable
- recall@k: 100.0% | distinct documents: 4/5 | hit@k: unjudged
- embed 0.000s | query 0.131s

1. [0.7772] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | प्राय सोधिने प्रश्नहरु : राष्ट्रिय परिचयपत्र
   - https://donidcr.gov.np/pages/abboyed-asked-questions--rational-identity-10 | crawled 2026-10-17 00:31:02.198147+05:45
   - १ . प्रश्न: राष्ट्रिय परिचयपत्र भनेको के हो ? उत्तर: राष्ट्रिय परिचयपत्र भनेको नागरिकहरूको वैयक्तिक (Demographic) तथा जैविक (Bio metric) विवरण समाबेस भएको विद्युतीय चिप्स र सुरक्षण सहितको स्मार्ट कार्...
   - verdict: p

2. [0.7732] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | None
   - https://giwmscdnone.gov.np/media/pdf_upload/Annual_2078_79_dfosnje.pdf | crawled 2026-10-17 00:15:56.972905+05:45 | OCR (text may be unreliable)
   - राष्ट्रिय परिचयपत्रको प्रयोग निम्नानुसार गर्न सकिनेछ | राहदानी प्राप्त गर्न मोबाईलको सिमकार्ड बैंकमा खाता खोल्न तथा खरिद गर्न कारोवार गर्न व्यक्तिगत घटना diigo iat भत्ता लिन सम्पत्ति खरिद विक्री गर्न...
   - verdict: n

3. [0.7477] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | None
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%B5%E0%A4%BE%E0%A4%B0%E0%A5%8D%E0%A4%B7%E0%A4%BF%E0%A4%95%20%E0%A4%AA%E0%A5%8D%E0%A4%B0%E0%A4%97%E0%A4%A4%E0%A5%80%20%E0%A4%AA%E0%A5%8D%E0%A4%B0%E0%A4%A4%E0%A4%BF%E0%A4%B5%E0%A5%87%E0%A4%A6%E0%A4%A8%20(%E0%A4%86.%E0%A4%B5.%E0%A5%A8%E0%A5%A6%E0%A5%AE%E0%A5%A6%E0%A5%A4%E0%A5%A6%E0%A5%AE%E0%A5%A7)dcb8a450-ef79-4fac-98c9-45d4677f10a7_c65m44y.pdf | crawled 2026-10-17 00:16:16.979923+05:45 | OCR (text may be unreliable)
   - अनुसूची ७ राष्ट्रिय परिचयपत्रसँग सम्बन्धित बारम्बार सोधिने प्रश्न १. राष्ट्रिय परिचयपत्र भनेको के हो? राष्ट्रिय परिचयपत्र भनेको नागरिकहरूको वैयक्तिक यक्तिक (Demographic) तथा जेविक (Biometric) विवरण सम...
   - verdict: p

4. [0.7477] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | None
   - https://giwmscdnone.gov.np/media/pdf_upload/Annual_2078_79_dfosnje.pdf | crawled 2026-10-17 00:15:56.972905+05:45 | OCR (text may be unreliable)
   - अनुसूची ४ राष्ट्रिय परिचयपत्रसँग सम्बन्धित बारम्बार सोधिने प्रश्न १. राष्ट्रिय परिचयपत्र भनेको के हो? राष्ट्रिय परिचयपत्र भनेको नागरिकहरूको वैयक्तिक (Demographic) तथा जैविक (Bio metric) विवरण समाबेस भ...
   - verdict: p

5. [0.7380] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | राष्ट्रिय परिचयपत्र परिपत्र
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%B0%E0%A4%BE%E0%A4%B7%E0%A5%8D%E0%A4%9F%E0%A5%8D%E0%A4%B0%E0%A4%BF%E0%A4%AF%20%E0%A4%AA%E0%A4%B0%E0%A4%BF%E0%A4%9A%E0%A4%AF%E0%A4%AA%E0%A4%A4%E0%A5%8D%E0%A4%B0%20%E0%A4%B0%E0%A4%A6%E0%A5%8D%E0%A4%A7%20%E0%A4%B8%E0%A4%AE%E0%A5%8D%E0%A4%AC%E0%A4%A8%E0%A5%8D%E0%A4%A7%E0%A4%AE%E0%A4%BE_thf0vkl.pdf | crawled 2026-10-17 00:31:06.601632+05:45 | OCR (text may be unreliable)
   - कायम भएको नागरिकताबाट पुनः आवेदन पेश भएमा NIN बाट छापिएको NID Card लाई प्रमुख जिल्ला अधिकारीको निर्णयअनुसार रह गरी NID Card Request After Card Rejection बाट Enrollment THATS च) यसरी Enrollment गर्दा क...
   - verdict: n

## q02: नागरिकताको प्रमाणपत्र हराएमा के गर्नुपर्छ?

- lang: ne | service: citizenship | expect: answerable
- recall@k: 100.0% | distinct documents: 3/5 | hit@k: unjudged
- embed 0.000s | query 0.093s

1. [0.7030] गृह मन्त्रालय | नेपाल-नागरिकता-नियमावली-२०६३
   - https://moha.gov.np/assets/2/%E0%A4%A8%E0%A5%87%E0%A4%AA%E0%A4%BE%E0%A4%B2_%E0%A4%A8%E0%A4%BE%E0%A4%97%E0%A4%B0%E0%A4%BF%E0%A4%95%E0%A4%A4%E0%A4%BE_%E0%A4%A8%E0%A4%BF%E0%A4%AF%E0%A4%AE%E0%A4%BE%E0%A4%B5%E0%A4%B2%E0%A5%80_%E0%A5%A8%E0%A5%A6%E0%A5%AC%E0%A5%A9%281%29.pdf/file | crawled 2026-10-16 19:27:44.813155+05:45 | OCR (text may be unreliable)
   - विदे' गको नागरिकता निस्सासहित lan निजलाई 0- पहिले नागरिकताको “\ रे ANTIK A त्यागेको निस्सासाहित stele पहिल नागरिकताका प्रमाणपत्र प्रदान गर्ने मन्त्रालय वा सम्बन्धित जिल्ला प्रशासन कार्यालयसमक्ष अनुसूच...
   - verdict: p

2. [0.6898] गृह मन्त्रालय | नेपाल-नागरिकता-नियमावली-२०६३
   - https://moha.gov.np/assets/2/%E0%A4%A8%E0%A5%87%E0%A4%AA%E0%A4%BE%E0%A4%B2_%E0%A4%A8%E0%A4%BE%E0%A4%97%E0%A4%B0%E0%A4%BF%E0%A4%95%E0%A4%A4%E0%A4%BE_%E0%A4%A8%E0%A4%BF%E0%A4%AF%E0%A4%AE%E0%A4%BE%E0%A4%B5%E0%A4%B2%E0%A5%80_%E0%A5%A8%E0%A5%A6%E0%A5%AC%E0%A5%A9%281%29.pdf/file | crawled 2026-10-16 19:27:44.813155+05:45 | OCR (text may be unreliable)
   - सम्मानार्थ नेपाली नागरिकताको प्रमाणपत्र जारी गर्नेछ । (७) यस नियमावली बमोजिम नागरिकताको प्रमाणपत्र जारी गर्ने अधिकारीले वंशजको नाताले वा जन्मको आधारमा नेपाली नागरिकताको प्रमाणपत्र जारी गर्दा अनुसूची-२...
   - verdict: p

3. [0.6644] कन्सुलर सेवा विभाग | नागरिक बडापत्र डाउनलोड गरेर हेर्नुहोस्
   - https://giwmscdnone.gov.np/media/files/Citizen-Charter_pu61yxq.pdf | crawled 2026-10-16 18:59:06.537447+05:45 | OCR (text may be unreliable)
   - कार्यालयबाट जारी भएको र सोही मृतकको नागरिकता प्रमाणपत्रको प्रतिलिपि कागजात स्थानीय तहको प्रमुख प्रशासकीय SS नागरिकताको प्रतिलिपि पुगेमा सोही अधिकृत वा पञ्जिकरण शाखा हेर्ने दिन अधिकृतस्तरको शाखा प्रमुख...
   - verdict: r

4. [0.6621] राहदानी विभाग | राहदानी कार्यविधि, २०७८
   - https://verification1.nepalpassport.gov.np/uploads/_9e7df32bc2.pdf | crawled 2026-10-16 19:00:36.394450+05:45 | OCR (text may be unreliable)
   - (घ) शैक्षिक प्रमाणपत्रअनुसार नाम र जन्म मिति कायम गर्नपर्ने भए सो प्रमाणपत्रको सक्कल कागजात । (३) राष्ट्रिय परिचयपत्र वा सोको नम्बर देखिने कागजात नभएको तर राष्ट्रिय परिचयपत्र नम्बर जानकारी भई उल्लेख ग...
   - verdict: n

5. [0.6587] गृह मन्त्रालय | नेपाल-नागरिकता-नियमावली-२०६३
   - https://moha.gov.np/assets/2/%E0%A4%A8%E0%A5%87%E0%A4%AA%E0%A4%BE%E0%A4%B2_%E0%A4%A8%E0%A4%BE%E0%A4%97%E0%A4%B0%E0%A4%BF%E0%A4%95%E0%A4%A4%E0%A4%BE_%E0%A4%A8%E0%A4%BF%E0%A4%AF%E0%A4%AE%E0%A4%BE%E0%A4%B5%E0%A4%B2%E0%A5%80_%E0%A5%A8%E0%A5%A6%E0%A5%AC%E0%A5%A9%281%29.pdf/file | crawled 2026-10-16 19:27:44.813155+05:45 | OCR (text may be unreliable)
   - आवश्यक कुरा बुझी पहिले लिएको नागरिकताको प्रमाणपत्र खिची संशोधनसहित अर्को नागरिकताको प्रमाणपत्र दिन सक्नेछ । नागरिकता टोली खटाउन सक्ने: (१) ऐनको दफा २२ को उपदफा (१) बमोजिम नेपाल सरकारले नागरिकताको प्रम...
   - verdict: p

## q03: राहदानी बनाउन कति शुल्क लाग्छ?

- lang: ne | service: passport | expect: answerable
- recall@k: 100.0% | distinct documents: 4/5 | hit@k: unjudged
- embed 0.000s | query 0.094s

1. [0.7649] राहदानी विभाग | Passport Brochure
   - https://verification1.nepalpassport.gov.np/uploads/Ll_LV_75m_Y_Mpj_Box1_Guw_Tql_FV_8h3vgw5_metac_G_Fzc3_Bvcn_Qt_Yn_Jv_Y2h1cm_Uuc_G_Rm_bf018aaf5a.pdf | crawled 2026-10-16 18:56:25.866557+05:45 | OCR (text may be unreliable)
   - राहदानी लिनु पर्दा: माथि उल्लिखित रकममा थप रकमरु ५, ०००।- आ. १० वर्ष मुनिका नाबालकको हकमा:- तीन दिनमा राहदानी लिनका लागि रु. ५,०००/- दुई दिनमा राहदानी लिनका लागि रु. ७,०००/- एक दिनमा राहदानी लिनका लाग...
   - verdict: r

2. [0.7596] राहदानी विभाग | Passport Brochure
   - https://verification1.nepalpassport.gov.np/uploads/Ll_LV_75m_Y_Mpj_Box1_Guw_Tql_FV_8h3vgw5_metac_G_Fzc3_Bvcn_Qt_Yn_Jv_Y2h1cm_Uuc_G_Rm_bf018aaf5a.pdf | crawled 2026-10-16 18:56:25.866557+05:45 | OCR (text may be unreliable)
   - 29mm No more than 34mm | y | ——— ४ | <_— 35mm को , विभाग वा Live Enrollment System लागू भएका विदेशस्थित नेपाली नियोगहरुमा आवेदक स्वयम् उपस्थित भै फोटो खिचाउनु पर्ने भएकोले वाहिरबाट फोटो खिचेर ल्याउनु...
   - verdict: n

3. [0.7497] राहदानी विभाग | नागरिक बडापत्र
   - https://verification1.nepalpassport.gov.np/uploads/2083_5_17_1f414175c3.pdf | crawled 2026-10-16 18:57:59.951435+05:45 | OCR (text may be unreliable)
   - १" नागरिकताको प्रमाणपत्र लिएको जिल्ला बाहेक अन्य जिल्ला प्रशासन कार्यालयबाट राहदानीको लागि आवेदन दिनेको हकमा विवाह दर्ताको प्रमाणपत्र वा बसाइँ-सराइको प्रमाणपत्रको VHT (राहदानी नियमावली २०७७, नियम ४(२)...
   - verdict: n

4. [0.7425] राहदानी विभाग | Proactive Disclosure
   - https://verification1.nepalpassport.gov.np/uploads/_64d2d4ca93.pdf | crawled 2026-10-16 18:56:33.886163+05:45 | OCR (text may be unreliable)
   - (तर प्रयोग भै सकेको वा एक वर्ष म्याद नाघेको भएमा नयाँ सरह शुल्क लाग्ने छ । ३) विशेष परिस्थिति (आगलागी, भूकम्प, बाढी जस्ता प्राकृतिक प्रकोप) परेकोमा वाहेक पाना च्यातिएको, केरमेट भएको वा अन्य कारणले राह...
   - verdict: p

5. [0.7340] राहदानी विभाग | राहदानी नियमावली, २०८१
   - https://verification1.nepalpassport.gov.np/uploads/2081_aa9800b22d.pdf | crawled 2026-10-16 19:00:22.409473+05:45 | OCR (text may be unreliable)
   - सोही खण्डमा उल्लेख भएको दस्तुरको पचास प्रतिशतका दरले हुने रकम थप दस्तुर । (ज) दश वर्षभन्दा कम उमेरका नाबालकको राहदानीको लागि निवेदन दिँदा खण्ड (क) को उपखण्ड (१), खण्ड (ख), (ग), (घ), (ङ) र (च) बमोजिम ल...
   - verdict: r

## q04: वैदेशिक रोजगारमा जान श्रम स्वीकृति कसरी लिने?

- lang: ne | service: foreign_employment | expect: answerable
- recall@k: 100.0% | distinct documents: 5/5 | hit@k: unjudged
- embed 0.000s | query 0.093s

1. [0.7379] वैदेशिक रोजगार विभाग | महत्वपूर्ण जानकारी
   - https://dofe.gov.np/pages/public-important | crawled 2026-10-17 00:22:07.316136+05:45
   - थप हेर्नुहोस A A वैदेशिक रोजगारमा जाने व्यक्तिहरुका लागि अत्यन्त जरुरी सूचना वैदेशिक रोजगारलाई सुरक्षित, व्यवस्थित र मर्यादित बनाई नेपाली कामदारहरुलाई वैदेशिक रोजगारीमा पठाउने सन्दर्भमा श्रम स्वीकृतिक...
   - verdict: r

2. [0.7152] वैदेशिक रोजगार विभाग | 13
   - https://giwmscdnone.gov.np/media/pdf_upload/website-live-automation_bwq95uf.pdf | crawled 2026-10-16 23:02:53.095137+05:45 | OCR (text may be unreliable)
   - नेपाल सरकार युवा, श्रम तथा रोजगार मन्त्रालय मिति: २०८३।०२।१८ नेपाल सरकार, मन्त्रिपरिषद्को मिति २०८२।१२।१३ को बैठकबाट स्वीकृत शासकीय सुधार सम्बन्धी १०० बुँदे कार्यसूचीको बुँदा नं २ सँग सम्बन्धित युवा,...
   - verdict: n

3. [0.7150] वैदेशिक रोजगार विभाग | 2
   - https://giwmscdnone.gov.np/media/pdf_upload/Document_2019010309550_9maqcnv.pdf | crawled 2026-10-16 23:37:22.770314+05:45
   - and decent; n protects the rights of migrant workers by scrutinizing the job notifications, the contracts and the appointment letters; and n provides “labour approval” for foreign employment through t...
   - verdict: r

4. [0.7138] वैदेशिक रोजगार विभाग | 20
   - https://giwmscdnone.gov.np/media/pdf_upload/Image_012_3irr3r5.pdf | crawled 2026-10-16 22:58:42.969240+05:45 | OCR (text may be unreliable)
   - नेपाल सरकार श्रम रोजगार तथा सामाजिक सुरक्षा मन्त्रालय वैदेशिक “रोजगार विभाग firs रोजगार fan ताहाचलकहोट माडौ वैदेशिक रोजगारीमा इराक गएका नेपाली श्रमिकहरुलाई श्रम स्वीकृती प्रदान गर्ने सम्बन्धी सुचना मि...
   - verdict: p

5. [0.7137] वैदेशिक रोजगार विभाग | 16
   - https://giwmscdnone.gov.np/media/pdf_upload/notice-1-2082-12-27_4ga8hee.pdf | crawled 2026-10-16 22:50:22.679404+05:45 | OCR (text may be unreliable)
   - ¥ नेपाल Web : dofe.gov.np श्रम, रोजगार TAT AGN सुरक्षा मन्त्रालय फोन नं. ०१-४७९२६७१ वैदेशिक विभाग (वैदेशिक art शाखा) ताहाचल, काठमाडौं पत्र संख्या: YOGR/GR चलानी नं: मिति: २०८२/१२/२७ सूचना। यस विभाग तथ...
   - verdict: n

## q05: सामाजिक सुरक्षा कोषमा योगदानकर्ता कसरी दर्ता हुने?

- lang: ne | service: social_security | expect: answerable
- recall@k: 100.0% | distinct documents: 4/5 | hit@k: unjudged
- embed 0.000s | query 0.094s

1. [0.7333] सामाजिक सुरक्षा कोष | भिडियोहरु
   - https://ssf.gov.np/videos | crawled 2026-10-16 19:21:03.664141+05:45
   - भिडियोहरु स्वरोजगारमा रहेका व्यक्ति सामाजिक सुरक्षा कोषमा कसरी आबद्द हुने ? श्रम स्वीकृति लिई सकेकाले विदेशबाट SSF कोषमा कसरी आवद्ध हुने सामजिक सुरक्षा कोषको योगदानकर्ताको खातामा के कति रकम जम्मा भएको...
   - verdict: p

2. [0.7277] सामाजिक सुरक्षा कोष | योगदानमा आधारित सामाजिक सुरक्षा ऐन, २०७४
   - https://ssf.gov.np/images/news/17655918798529_%E0%A4%AF%E0%A5%8B%E0%A4%97%E0%A4%A6%E0%A4%BE%E0%A4%A8%E0%A4%AE%E0%A4%BE%20%E0%A4%86%E0%A4%A7%E0%A4%BE%E0%A4%B0%E0%A4%BF%E0%A4%A4%20%E0%A4%B8%E0%A4%BE%E0%A4%AE%E0%A4%BE%E0%A4%9C%E0%A4%BF%E0%A4%95%20%E0%A4%B8%E0%A5%81%E0%A4%B0%E0%A4%95%E0%A5%8D%E0%A4%B7%E0%A4%BE%20%E0%A4%90%E0%A4%A8,%20%E0%A5%A8%E0%A5%A6%E0%A5%AD%E0%A5%AA.pdf | crawled 2026-10-16 19:09:31.876217+05:45 | OCR (text may be unreliable)
   - सामाजिक सुरक्षा पाउने योगदानकर्ताको अभिलेख र दर्ताः (१) सामाजिक सुरक्षा प्राप्त गर्ने योगदानकर्ता समितिले तोके बमोजिमको अभिलेख प्रणालीमा आवद्ध हुनु पर्नेछ। (२) उपदफा (१) को प्रयोजनको लागि समितिले नेपा...
   - verdict: r

3. [0.7180] सामाजिक सुरक्षा कोष | सामाजिक सुरक्षा खबरको चौथो अङ्क प्रकाशित !!!
   - https://ssf.gov.np/images/news/16186699046542_newsletter-vol-4.pdf | crawled 2026-10-16 19:13:51.427054+05:45 | OCR (text may be unreliable)
   - सम्मानजनक जीवनयापन गर्नका लागि ठूलो योगदान गरेको छ । त्यहाँ सामाजिक न्याय कायम गर्नका लागि सामाजिक सुरक्षाको महत्वपूर्ण भूमिका देखिन्छ । विश्व श्रम संगठनले अगाडि सारेका सामाजिक सुरक्षासम्बन्धी मान्यता...
   - verdict: n

4. [0.7120] सामाजिक सुरक्षा कोष | सामाजिक सुरक्षा खबरको चौथो अङ्क प्रकाशित !!!
   - https://ssf.gov.np/images/news/16186699046542_newsletter-vol-4.pdf | crawled 2026-10-16 19:13:51.427054+05:45 | OCR (text may be unreliable)
   - change log in with Emplorer Registration Login form change record after finalize you have to click on submit button.after submit you can not change filled record 1G Step 6 : SSF verify this record Aft...
   - verdict: p

5. [0.7117] सामाजिक सुरक्षा कोष | योगदानमा आधारित सामाजिक सुरक्षा नियमावली, २०७५
   - https://ssf.gov.np/images/news/16186730208783_contribution-based-ssf-rule-2075.pdf | crawled 2026-10-16 19:09:42.055191+05:45 | OCR (text may be unreliable)
   - सामाजिक सुरक्षा योजनामा सहभागी हुन सक्नेछन्। अनौपचारिक क्षेत्रका श्रमिक तथा स्वरोजगारमा रहेका व्यक्तिको सामाजिक सुरक्षाः!१। अनोपचारिक क्षेत्रका श्रमिक तथा स्वरोजगारमा रहेका व्यक्ति समितिको सिफारिस बमो...
   - verdict: p

## q06: स्थायी लेखा नम्बर कसरी लिने?

- lang: ne | service: pan_tax | expect: answerable
- recall@k: 100.0% | distinct documents: 1/5 | hit@k: unjudged
- embed 0.000s | query 0.092s

1. [0.7527] आन्तरिक राजस्व विभाग | बारम्बार सोधिने प्रश्नहरु
   - https://ird.gov.np/faq/ | crawled 2026-10-17 10:23:32.009412+05:45
   - स्थायी लेखा नम्बर के हो ? कर प्रयोजनको लागि प्रत्येक करदातालाई पहिचान दिन दिइने अद्वितिय (Unique) र स्थायी (Permanent) संकेत हो । यो नौ (९) अंकको हुन्छ । यो संकेत एक पटक लिई सकेपछि उही व्यक्तिले व्यवस...
   - verdict: p

2. [0.7431] आन्तरिक राजस्व विभाग | बारम्बार सोधिने प्रश्नहरु
   - https://ird.gov.np/faq/ | crawled 2026-10-17 10:23:32.009412+05:45
   - बक्तव्यले कुनै ब्यक्तिले कुनै आर्थिक वर्षमा आय आर्जन गर्ने कार्य (जस्तै तलब, भत्ता, ज्याला, तथा घर बहाल लगायत) गर्दछ भने ती सबै ब्यक्तिले अनिवार्य रुपमा ब्यक्तिगत स्थायी लेखा नम्बर (PAN) लिनु पर्ने व्...
   - verdict: p

3. [0.7351] आन्तरिक राजस्व विभाग | बारम्बार सोधिने प्रश्नहरु
   - https://ird.gov.np/faq/ | crawled 2026-10-17 10:23:32.009412+05:45
   - PAN for all (सबैका लागि स्थायी लेखा नम्बर) भनेको के हो? कुनै ब्यक्तिले कुनै आर्थिक वर्षमा आय आर्जन गर्ने कार्य (जस्तै तलब, भत्ता, ज्याला, तथा घर बहाल लगायत) गर्दछ भने ती सबै ब्यक्तिले अनिवार्य रुपमा ब...
   - verdict: p

4. [0.7321] आन्तरिक राजस्व विभाग | बारम्बार सोधिने प्रश्नहरु
   - https://ird.gov.np/faq/ | crawled 2026-10-17 10:23:32.009412+05:45
   - ब्यक्तिगत स्थायी लेखा नम्बर लिन अनलाइन विवरण भर्दा प्रयोग गर्ने युजर आइ डी र पासवर्ड के राख्नु पर्दछ ? ब्यक्तिगत स्थायी लेखा नम्बर लिन अनलाइन विवरण भर्दा प्रयोग गर्ने युजर आइ डी र पासवर्डमा आफुलाई सजि...
   - verdict: p

5. [0.7220] आन्तरिक राजस्व विभाग | बारम्बार सोधिने प्रश्नहरु
   - https://ird.gov.np/faq/ | crawled 2026-10-17 10:23:32.009412+05:45
   - स्थायी लेखा नम्बर लिन अनलाइन विवरण भर्दा प्रयोग गर्ने युजर आइ डी र पासवर्ड के राख्नु पर्दछ ? स्थायी लेखा नम्बर लिन अनलाइन विवरण भर्दा प्रयोग गर्ने युजर आइ डी र पासवर्डमा आफुलाई सजिलो हुने र सम्झन सक्न...
   - verdict: n

## q07: passport kasari banaune

- lang: rn | service: passport | expect: answerable
- recall@k: 100.0% | distinct documents: 4/5 | hit@k: unjudged
- embed 0.000s | query 0.093s

1. [0.5401] राहदानी विभाग | राहदानी नियमावली, २०७७-१
   - https://verification1.nepalpassport.gov.np/uploads/13_xlv20s9_cc8d8e6054.pdf | crawled 2026-10-16 18:56:38.084833+05:45 | OCR (text may be unreliable)
   - ६. “qh” a Government of Nepal Ministry of Foreign Affairs, Department of Passport [~ धी 35mm X 45mm PASSPORT APPLICATION FORM Batietser: Colour Pigs Please fill in each box with one character and leav...
   - verdict: p

2. [0.5369] राहदानी विभाग | राहदानी नियमावली, २०७७
   - https://verification1.nepalpassport.gov.np/uploads/_3d4c0b22b2.pdf | crawled 2026-10-16 18:56:41.890468+05:45 | OCR (text may be unreliable)
   - Ministry of Foreign Affairs, Department of Passports ePASSPORT APPLICATION FORM QR Code Personal Information/4fenia विवरण 1. Surname/az * 2. Given Names/ary * | 3. Place of 8ाती॥/जन्मस्थान * (District...
   - verdict: p

3. [0.5358] राहदानी विभाग | ISO 3166-1-alpha-3 for Personalization of Place of Birth (Country) in e-Passport
   - https://verification1.nepalpassport.gov.np/uploads/ISO_3166_1_alpha_3_for_Personalization_of_Place_of_Birth_Country_in_e_Passport_2b8b66fb86.pdf | crawled 2026-10-16 18:56:43.816999+05:45
   - ISO 3166-1-alpha-3 for Personalization of Place of Birth (Country) in e-Passport ALPHA3_CODE DESCRIPTION ABW Aruba AFG Afghanistan AGO Angola AIA Anguilla ALA Åland Islands ALB Albania AND Andorra ANT...
   - verdict: n

4. [0.5345] राहदानी विभाग | राहदानी नियमावली, २०७७-१
   - https://verification1.nepalpassport.gov.np/uploads/13_xlv20s9_cc8d8e6054.pdf | crawled 2026-10-16 18:56:38.084833+05:45 | OCR (text may be unreliable)
   - पासपोर्ट) को बहाल अवधि निजको सेवा अवधि र उमेर समेतलाई बिचार गरी बढीमा दश वर्षको हुनेछ । (४) उपनियम (२) बमोजिम नियोगबाट जारी गरिएको सिम्यान्स अभिलेख किताब (सिम्यान्स पासपोर्ट) को विवरण नियोगले मासिक रु...
   - verdict: n

5. [0.5343] राहदानी विभाग | Passport Brochure
   - https://verification1.nepalpassport.gov.np/uploads/Ll_LV_75m_Y_Mpj_Box1_Guw_Tql_FV_8h3vgw5_metac_G_Fzc3_Bvcn_Qt_Yn_Jv_Y2h1cm_Uuc_G_Rm_bf018aaf5a.pdf | crawled 2026-10-16 18:56:25.866557+05:45 | OCR (text may be unreliable)
   - क. रीतपूर्वक भरिएको आवेदन फाराम २ प्रति वा प्रत्यक्ष दर्ता प्रणाली लागु गरिएका नियोगको हकमा रीतपूर्वक भरिएको अनलाईन दरखास्त फाराम १ प्रति, 3 ख. नेपाली नागरिकताको प्रमाणपत्रको सक्घल प्रति र सोको प्रतिल...
   - verdict: r

## q08: nagarikta pramanpatra kasari banaune

- lang: rn | service: citizenship | expect: answerable
- recall@k: 100.0% | distinct documents: 2/5 | hit@k: unjudged
- embed 0.000s | query 0.099s

1. [0.4639] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 4
   - https://giwmscdnone.gov.np/media/pdf_upload/Implementation%20Progress%20Report%20on%20Orders%20Issued%20by%20the%20Supreme%20Court%20in%20Disputes%20of%20Public%20Interest_mhb7o9f.pdf | crawled 2026-10-17 00:23:27.657381+05:45
   - wo- ७/१४ बााँकी रहेको अथावत ् बढी भएको जग्गा वफताव पाऊाँ तथा फै सला कार्ावन्र्वर्ि १०८९ भौनतक भिी नमनत २०६९।३।२० समेतमा पूर्वावञ् चल महाशाखाले नमनत न्त्जत पर्वु ावधार नडनभजि कार्ावलर् ५ ििं. नडनभजि प्...
   - verdict: n

2. [0.4585] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 4
   - https://giwmscdnone.gov.np/media/pdf_upload/Implementation%20Progress%20Report%20on%20Orders%20Issued%20by%20the%20Supreme%20Court%20in%20Disputes%20of%20Public%20Interest_mhb7o9f.pdf | crawled 2026-10-17 00:23:27.657381+05:45
   - 18 ०७४-WO-०३६५ २०८०-०२-२२ न्त्जलला प्रशासि कार्ावलर् सिु सरी तथा धराि मिु रनसिंह राजपतु प्र.म.का./भनूम उपमहािगरपानलकाले समन्र्वर् कार्म गरी ररट निर्वेदक र व्र्र्वस्था, सहकारी वर्वपक्षी ॐ न्त्शर्वशन्त्...
   - verdict: n

3. [0.4583] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 4
   - https://giwmscdnone.gov.np/media/pdf_upload/Implementation%20Progress%20Report%20on%20Orders%20Issued%20by%20the%20Supreme%20Court%20in%20Disputes%20of%20Public%20Interest_mhb7o9f.pdf | crawled 2026-10-17 00:23:27.657381+05:45
   - व्र्र्वस्था अिरुु प निर्वेदकहरुको उमेरको आधारमा िागररकता तथा िाबानलग पररचर्परको लानग आर्वश्र्क नसफाररस प्रदाि गि वु भिी वर्वपक्षी गोकणेश्वर िगरपानलका र्वडा ििं. 8 तथा सो र्वडाका र्वडा अध्र्क्षको िाममा...
   - verdict: n

4. [0.4573] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 4
   - https://giwmscdnone.gov.np/media/pdf_upload/Report_hprat6w.pdf | crawled 2026-10-17 00:11:13.701236+05:45
   - अनधर्विा प्रकाश प्रधािमन्री तथा समािता, वर्वभेदवहिता, समता, समार्वेशीता, सनमनतको नमनत िेपाली मन्त्न्रपररषद्को सहभानगता सम्बन्धी हक अनधकारको प्रचलि र २०८३/०३/१० को निणर्व कार्ालव र्समेत समान्त्जक न्र्ा...
   - verdict: n

5. [0.4537] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 4
   - https://giwmscdnone.gov.np/media/pdf_upload/Report_hprat6w.pdf | crawled 2026-10-17 00:11:13.701236+05:45
   - आर्वश्र्क कािूि बमोन्त्जमको निकाश ददई कािूि बमोन्त्जमको रोर्ल्टी नलि ु भिी वर्वपक्षीहरुको िाममा परमादेश जारी हिु े ठहछव। 52. ररट ििं. 2066/09/01प्रधािमन्री काठमाण्डौ उपत्र्काको भनूमगत जलस्रोतको ऊजाव,...
   - verdict: n

## q09: rastriya parichaypatra ko lagi kun office jane parchha

- lang: rn | service: national_id | expect: answerable
- recall@k: 100.0% | distinct documents: 5/5 | hit@k: unjudged
- embed 0.000s | query 0.090s

1. [0.5055] आन्तरिक राजस्व विभाग | विरेन्द्र राज पाण्डे
   - https://ird.gov.np/office/inlandrevenueofficekoteshwor/our-team-detail/194147/ | crawled 2026-10-17 09:18:29.616782+05:45
   - Inland Revenue Office Koteshwor Tax Office Koteshwor, Pepsicola, Kathmandu Search A.D.: Nepal Samvat: ११४६ कौलाथ्व षष्ठी - ६ Home Staff Details Search Submit Birendra Raj Pandey Tax Officer 015199348...
   - verdict: n

2. [0.5000] आन्तरिक राजस्व विभाग | प्रेमराज पोख्रेल
   - https://ird.gov.np/office/inlandrevenueofficebhairahawa/our-team-detail/13378/ | crawled 2026-10-17 10:13:01.565091+05:45
   - Inland Revenue Office, Bhairahawa Search Important Notice कार्यालयको कार्यक्षेत्र A.D.: Nepal Samvat: ११४६ कौलाथ्व षष्ठी - ६ Home Staff Details Search Submit Prem Raj Pokhrel Chief Tax Officer 9857017...
   - verdict: n

3. [0.4806] आन्तरिक राजस्व विभाग | रामचा महर्जन
   - https://ird.gov.np/office/inlandrevenueofficelalitpur1/our-team-detail/194124/ | crawled 2026-10-17 09:09:49.407610+05:45
   - Inland Revenue Office Lalitpur 1 Harihar Bhawan, Lalitpur Search A.D.: Nepal Samvat: ११४६ कौलाथ्व षष्ठी - ६ Home Staff Details Search Submit Ramcha Maharjan ह.स.चा. Contact information iro23@ird.gov.n...
   - verdict: n

4. [0.4784] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | 18
   - https://giwmscdnone.gov.np/media/pdf_upload/shortlistfinal_compressed_vzyckkw.pdf | crawled 2026-10-17 00:35:46.968988+05:45 | OCR (text may be unreliable)
   - Karbir Singh दार्चुला, मार्मा [७० ७० | 78448 | JANAKMAHARA | जनक महरा | Mahara dame Mahara | गाउँपालिका JANARDAN जनार्दन thakur prasad Ramakanta बर्दिया, inet = 67598 | PAUDEL पौडेल paudel aha बालिका...
   - verdict: n

5. [0.4771] वैदेशिक रोजगार विभाग | None
   - https://giwmscdnone.gov.np/media/pdf_upload/Document_2018072811440_s5gcrdo.pdf | crawled 2026-10-16 23:39:12.812899+05:45
   - 11297 176053 Qatar PRATIGYA MANAGEMENT SERVICE PVT. LTD. 65 0 65 11298 138278 Qatar PRAYAS RE-EMPLOYMENT CONSULTANT (PVT.) LTD. 35 0 35 11299 167947 Qatar PRAYAS RE-EMPLOYMENT CONSULTANT (PVT.) LTD. 6...
   - verdict: n

## q10: PAN number online kasari banaune

- lang: rn | service: pan_tax | expect: answerable
- recall@k: 100.0% | distinct documents: 2/5 | hit@k: unjudged
- embed 0.000s | query 0.092s

1. [0.5674] आन्तरिक राजस्व विभाग | बारम्बार सोधिने प्रश्नहरु
   - https://ird.gov.np/faq/ | crawled 2026-10-17 10:23:32.009412+05:45
   - आफु बसेकै ठाउँबाट PAN पाउन सकिन्छ ? जुनसुकै ठाउँबाट इन्टरनेट मार्फत् फाराम डाउनलोड गरी अनलाईनबाट नै PAN का लागि आवेदन गर्न सकिन्छ । यसरी अनलाईन आवेदन फाराम भर्दा प्राप्त भएको निस्सा (सब्मिशन नम्बर) लि...
   - verdict: r

2. [0.5634] आन्तरिक राजस्व विभाग | बारम्बार सोधिने प्रश्नहरु
   - https://ird.gov.np/faq/ | crawled 2026-10-17 10:23:32.009412+05:45
   - Business PAN को लागि Online Application कसरी गरिन्छ ? स्थायी लेखा नम्बर (PAN ) लिने तरिका (Registration Process ) Mozilla Firefox वेब व्राउजर प्रयोग गरी ird.gov.np पेज लोड गर्नुहोस । होमपेजमा भएको tax...
   - verdict: r

3. [0.5485] आन्तरिक राजस्व विभाग | डाउनलोड
   - https://giwmscdnone.gov.np/media/pdf_upload/2049289650_e9bgboj.pdf | crawled 2026-10-16 22:37:29.670753+05:45
   - वाशरजष्य संघ, रेलरारी उद्ोि वाशरजष्य नमरर (PAN) रताथि िनदे, डे-०१ खनालले मझौजरु ा कर काननु त्ा कर संघ, के रारारी वष्यापार प्रवन्ध सरमरत र समरन्धी अनलाईन माधष्यमराट संचालन प्रवववष् िरर आष्य वववरर पेश ि...
   - verdict: n

4. [0.5312] आन्तरिक राजस्व विभाग | बारम्बार सोधिने प्रश्नहरु
   - https://ird.gov.np/faq/ | crawled 2026-10-17 10:23:32.009412+05:45
   - नाम, जन्म मिति, नागरिकता/परिचयपत्र नम्बर बारे जानकारी गराउनु पर्दछ।सो साथ नागरिकताको प्रमाणपत्रको प्रतिलिपी, विदेशीको हकमा राहदानी वा सम्बन्धित कुटनैतिक नियोगद्वारा जारी गरिएको परिचयपत्र, स्थानीय रोजग...
   - verdict: p

5. [0.5283] आन्तरिक राजस्व विभाग | बारम्बार सोधिने प्रश्नहरु
   - https://ird.gov.np/faq/ | crawled 2026-10-17 10:23:32.009412+05:45
   - बक्तव्यले कुनै ब्यक्तिले कुनै आर्थिक वर्षमा आय आर्जन गर्ने कार्य (जस्तै तलब, भत्ता, ज्याला, तथा घर बहाल लगायत) गर्दछ भने ती सबै ब्यक्तिले अनिवार्य रुपमा ब्यक्तिगत स्थायी लेखा नम्बर (PAN) लिनु पर्ने व्...
   - verdict: p

## q11: foreign employment ko labour permit kati din ma aauchha

- lang: rn | service: foreign_employment | expect: answerable
- recall@k: 100.0% | distinct documents: 4/5 | hit@k: unjudged
- embed 0.000s | query 0.092s

1. [0.6265] वैदेशिक रोजगार विभाग | None
   - https://giwmscdnone.gov.np/media/pdf_upload/Image_009_eofvoo5.pdf | crawled 2026-10-16 23:37:52.687726+05:45 | OCR (text may be unreliable)
   - | [ सरकार क hrs Ae सती बैदेशिक रोजगार विभाग, ताहाचलद्वारा जारी “नर a ry प्रेश विज्ञप्ति हालका दिनहरुमा फेसबुक, टिकटक, भाइवर, युटुव तथा हाट्सएप लगायतका सामाजिक सञ्जालहरुवाट युरोपका आकर्षक मुलुक, तलव र...
   - verdict: n

2. [0.6245] वैदेशिक रोजगार विभाग | 2
   - https://giwmscdnone.gov.np/media/pdf_upload/Document_2019010309550_9maqcnv.pdf | crawled 2026-10-16 23:37:22.770314+05:45
   - and decent; n protects the rights of migrant workers by scrutinizing the job notifications, the contracts and the appointment letters; and n provides “labour approval” for foreign employment through t...
   - verdict: p

3. [0.6233] वैदेशिक रोजगार विभाग | None
   - https://giwmscdnone.gov.np/media/pdf_upload/The%20Foreign%20Employment%20Rules%202064%20(2008)_rssdsda.pdf | crawled 2026-10-16 23:33:01.380504+05:45
   - www.lawcommission.gov.np 32 www.lawcommission.gov.np Schedule 3 (Relating to sub-rule (2) of Rule 6) Government of Nepal Ministry of Labour and Transport Management Department of Foreign Employment Fo...
   - verdict: p

4. [0.6174] वैदेशिक रोजगार विभाग | 2
   - https://giwmscdnone.gov.np/media/pdf_upload/Document_2019010309160_pzs8oqq.pdf | crawled 2026-10-16 23:37:32.746341+05:45
   - recruited for a particular job and has signed the contract, the handling agency registers the migrant with the Department through the application for the labour permit to travel abroad. At that point,...
   - verdict: p

5. [0.6166] वैदेशिक रोजगार विभाग | None
   - https://giwmscdnone.gov.np/media/pdf_upload/The%20Foreign%20Employment%20Rules%202064%20(2008)_rssdsda.pdf | crawled 2026-10-16 23:33:01.380504+05:45
   - resources: 5 (j) Having received reward pursuant to rule 45: l0 www.lawcommission.gov.np 30 www.lawcommission.gov.np Schedule 2 (Relating to Sub-rule (l) of Rule 6) Form of application to be made for...
   - verdict: p

## q12: What documents are required for a Nepali passport?

- lang: en | service: passport | expect: answerable
- recall@k: 100.0% | distinct documents: 3/5 | hit@k: unjudged
- embed 0.000s | query 0.092s

1. [0.7753] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | None
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%B0%E0%A4%BE%E0%A4%B7%E0%A5%8D%E0%A4%9F%E0%A5%8D%E0%A4%B0%E0%A4%BF%E0%A4%AF%20%E0%A4%AA%E0%A4%B0%E0%A4%BF%E0%A4%9A%E0%A4%AF%E0%A4%AA%E0%A4%A4%E0%A5%8D%E0%A4%B0%20%E0%A4%A4%E0%A4%A5%E0%A4%BE%20%E0%A4%AA%E0%A4%9E%E0%A5%8D%E0%A4%9C%E0%A5%80%E0%A4%95%E0%A4%B0%E0%A4%A3%20%E0%A4%A8%E0%A4%BF%E0%A4%AF%E0%A4%AE%E0%A4%BE%E0%A4%B5%E0%A4%B2%E0%A5%80%2C%20%E0%A5%A8%E0%A5%A6%E0%A5%AD%E0%A5%AD_kjkozd5.pdf | crawled 2026-10-17 00:16:36.468432+05:45
   - Passport no.: Passport Type: Permanent Address: Academic Qualification: Occupation in Nepal: Religion: email address: Contact Number: Address of Nepal: Province: District : Rural Municipality/ Municip...
   - verdict: n

2. [0.6963] कन्सुलर सेवा विभाग | कन्सुलर हातेपुस्तिका PDF
   - https://giwmscdnone.gov.np/media/files/Protocol%20and%20Consular%20Handbook-2024%20(1)_7fgiprz_inecjqi.pdf | crawled 2026-10-16 19:11:16.665666+05:45
   - Members of the Diplomatic Missions, Consular Posts, United Nations and International Organizations are required to notify the birth of their new-born child in Nepal to the Consular Department followin...
   - verdict: n

3. [0.6920] अध्यागमन विभाग | भिसा शुल्क र कागजात
   - https://immigration.gov.np/visa-fees-and-documents | crawled 2026-10-16 18:59:18.623185+05:45
   - Relation certificate from local body Nepali kin's citizenship certificate Birth certificate or relation docs Physical presence of kin Related to Nepali citizens 4D Marriage Foreigners married to a Nep...
   - verdict: n

4. [0.6890] कन्सुलर सेवा विभाग | कन्सुलर हातेपुस्तिका PDF
   - https://giwmscdnone.gov.np/media/files/Protocol%20and%20Consular%20Handbook-2024%20(1)_7fgiprz_inecjqi.pdf | crawled 2026-10-16 19:11:16.665666+05:45
   - on it and signed by the applicant. Application form is available at https://www.nepalconsular.gov.np/public/ 3. Copy of the existing visa issued by the Department, Nepali Diplomatic Missions or immigr...
   - verdict: n

5. [0.6819] अध्यागमन विभाग | भिसा शुल्क र कागजात
   - https://immigration.gov.np/visa-fees-and-documents | crawled 2026-10-16 18:59:18.623185+05:45
   - Nepal Visa Types & Requirements Department of Immigration # Visa Type Description Issued By Fee (USD) Required Documents Who Can Apply 1 Diplomatic Holders of diplomatic passports recommended by their...
   - verdict: n

## q13: How do I register as a contributor to the Social Security Fund?

- lang: en | service: social_security | expect: answerable
- recall@k: 100.0% | distinct documents: 3/5 | hit@k: unjudged
- embed 0.000s | query 0.093s

1. [0.6958] सामाजिक सुरक्षा कोष | सामाजिक सुरक्षा खबरको चौथो अङ्क प्रकाशित !!!
   - https://ssf.gov.np/images/news/16186699046542_newsletter-vol-4.pdf | crawled 2026-10-16 19:13:51.427054+05:45 | OCR (text may be unreliable)
   - change log in with Emplorer Registration Login form change record after finalize you have to click on submit button.after submit you can not change filled record 1G Step 6 : SSF verify this record Aft...
   - verdict: p

2. [0.6817] सामाजिक सुरक्षा कोष | अवकाश रकम दाबी गर्ने प्रक्रिया
   - https://ssf.gov.np/images/news/16775525458657_retirement_withdraw_process.pdf | crawled 2026-10-16 19:03:50.204216+05:45 | OCR (text may be unreliable)
   - अवकाश रकम दाबी गर्ने Online Wear Step 1: Contibutor Portal Login गर्ने > कुनै web browser (e.g. Google Chrome, Mozilla Firefox, etc.) मा गई कोषको पोर्टल sosys.ssf.gov.np खोल्ने र Contributor Portal मे...
   - verdict: n

3. [0.6763] सामाजिक सुरक्षा कोष | सामाजिक सुरक्षा खबरको चौथो अङ्क प्रकाशित !!!
   - https://ssf.gov.np/images/news/16186699046542_newsletter-vol-4.pdf | crawled 2026-10-16 19:13:51.427054+05:45 | OCR (text may be unreliable)
   - सम्मानजनक जीवनयापन गर्नका लागि ठूलो योगदान गरेको छ । त्यहाँ सामाजिक न्याय कायम गर्नका लागि सामाजिक सुरक्षाको महत्वपूर्ण भूमिका देखिन्छ । विश्व श्रम संगठनले अगाडि सारेका सामाजिक सुरक्षासम्बन्धी मान्यता...
   - verdict: n

4. [0.6688] सामाजिक सुरक्षा कोष | अवकाश रकम दाबी गर्ने प्रक्रिया
   - https://ssf.gov.np/images/news/16775525458657_retirement_withdraw_process.pdf | crawled 2026-10-16 19:03:50.204216+05:45 | OCR (text may be unreliable)
   - =] Note For Contributor Portal : tt Ste 12 : By using contributor user name password and SSID vou can login to Contributor Portal __ > Contributor Portal बाट योगदानकर्ताले आफ्नो Username, Password र S...
   - verdict: n

5. [0.6598] सामाजिक सुरक्षा कोष | भिडियोहरु
   - https://ssf.gov.np/videos | crawled 2026-10-16 19:21:03.664141+05:45
   - भिडियोहरु स्वरोजगारमा रहेका व्यक्ति सामाजिक सुरक्षा कोषमा कसरी आबद्द हुने ? श्रम स्वीकृति लिई सकेकाले विदेशबाट SSF कोषमा कसरी आवद्ध हुने सामजिक सुरक्षा कोषको योगदानकर्ताको खातामा के कति रकम जम्मा भएको...
   - verdict: p

## q14: What is the visa fee for tourists entering Nepal?

- lang: en | service: visa | expect: answerable
- recall@k: 100.0% | distinct documents: 3/5 | hit@k: unjudged
- embed 0.000s | query 0.093s

1. [0.7313] अध्यागमन विभाग | भिषा सम्बन्धी जानकारी
   - https://immigration.gov.np/visa-information | crawled 2026-10-16 19:15:45.520794+05:45
   - If you obtained a visa from a Nepalese Diplomatic Mission, you must enter Nepal within six months of the visa issue date. Your total stay is counted from the day you enter Nepal. On-Arrival Visa Fees...
   - verdict: r

2. [0.7258] अध्यागमन विभाग | विद्युतीय यात्रा अनुमति (ETA)
   - https://immigration.gov.np/eta-visa-nepal | crawled 2026-10-16 19:15:49.557225+05:45
   - Upload your passport copy, photograph, and any supporting documents required by the Mission. Pay Visa Fee Follow your Embassy's payment instructions (may vary by mission - bank transfer or online). Co...
   - verdict: p

3. [0.6977] अध्यागमन विभाग | भिषा सम्बन्धी जानकारी
   - https://immigration.gov.np/visa-information | crawled 2026-10-16 19:15:45.520794+05:45
   - Additional documents for Researchers: Offer/Appointment letter from a Nepali Academic Institution (e.g. University) and General Agreement between two Academic Institutions (Nepal and abroad). Re-entry...
   - verdict: n

4. [0.6934] अध्यागमन विभाग | भिसा शुल्क र कागजात
   - https://immigration.gov.np/visa-fees-and-documents | crawled 2026-10-16 18:59:18.623185+05:45
   - Nepal Visa Types & Requirements Department of Immigration # Visa Type Description Issued By Fee (USD) Required Documents Who Can Apply 1 Diplomatic Holders of diplomatic passports recommended by their...
   - verdict: r

5. [0.6889] अध्यागमन विभाग | विद्युतीय यात्रा अनुमति (ETA)
   - https://immigration.gov.np/eta-visa-nepal | crawled 2026-10-16 19:15:49.557225+05:45
   - NRN Card Holders Non-Residential Nepalese (NRN) citizenship or card holders issued by Ministry of Foreign Affairs. Indian citizens do not require a visa to enter Nepal. Gratis visa applicants must sti...
   - verdict: p

## q15: Where do I apply for a driving licence in Nepal?

- lang: en | service: driving_licence | expect: thin
- recall@k: 100.0% | distinct documents: 3/5 | hit@k: unjudged
- embed 0.000s | query 0.094s

1. [0.7245] यातायात व्यवस्था विभाग | click here for english
   - https://giwmscdnone.gov.np/media/files/Category%20AK%202082-83%20English%20(1)_jfsw4vq.pdf | crawled 2026-10-16 19:22:56.636479+05:45
   - (C) Local Government (D) None of the above 23 Correct Answer Q.No. Question A B C D On which side of the road is driving done in Nepal? 202 (A) Right side (B) Left side √ (C) Either side (D) All of th...
   - verdict: n

2. [0.6777] कन्सुलर सेवा विभाग | कन्सुलर हातेपुस्तिका PDF
   - https://giwmscdnone.gov.np/media/files/Protocol%20and%20Consular%20Handbook-2024%20(1)_7fgiprz_inecjqi.pdf | crawled 2026-10-16 19:11:16.665666+05:45
   - Number plate only for official purpose. 9.13 Procedure of Obtaining Nepali Driving Licence It is against the law to drive a vehicle in Nepal without having a driving licence issued by the competent Ne...
   - verdict: r

3. [0.6769] परराष्ट्र मन्त्रालय | None
   - https://mofa.gov.np/pages/contact-office--birgunj-14 | crawled 2026-10-17 09:56:00.013551+05:45
   - Complaints relating to the police: Nepalese nationals seeking help of the Indian Police in relation to their complaints against an Indian national or institution are first required to lodge an applica...
   - verdict: n

4. [0.6613] यातायात व्यवस्था विभाग | click here for english
   - https://giwmscdnone.gov.np/media/files/Category%20AK%202082-83%20English%20(1)_jfsw4vq.pdf | crawled 2026-10-16 19:22:56.636479+05:45
   - (C) It should not be carried while driving (D) All of the above Under which of the following conditions can traffic police take action? 193 (A) Illegible number plate √ (B) Driving without paying vehi...
   - verdict: n

5. [0.6347] यातायात व्यवस्था विभाग | click here for english
   - https://giwmscdnone.gov.np/media/files/Category%20AK%202082-83%20English%20(1)_jfsw4vq.pdf | crawled 2026-10-16 19:22:56.636479+05:45
   - The guidelines received approval from the Government of Nepal, Ministry of Physical Infrastructure and Transport by the miniserl level decisson on 2078/03/08 B.S. and were first amended by the Departm...
   - verdict: n

## q16: What does the Inland Revenue Department's citizen charter contain?

- lang: en | service: citizen_charter | expect: thin
- recall@k: 100.0% | distinct documents: 3/5 | hit@k: unjudged
- embed 0.000s | query 0.091s

1. [0.5564] आन्तरिक राजस्व विभाग | डाउनलोड
   - https://giwmscdnone.gov.np/media/pdf_upload/2_gsy5n4f.pdf | crawled 2026-10-16 22:37:09.396241+05:45
   - success depends upon the level of voluntary compliance by taxpayers. To raise the level of voluntary compliance, inter alia, tax policy/laws must be comprehensive and clear. As the principal tax polic...
   - verdict: n

2. [0.5494] आन्तरिक राजस्व विभाग | डाउनलोड
   - https://giwmscdnone.gov.np/media/pdf_upload/3_rxb15mu.pdf | crawled 2026-10-16 22:36:59.363407+05:45
   - IRD Reform Plan 2012/13 - 2014/15 I. BACKGROUND The Inland Revenue Department (IRD) falls under the auspices of the Ministry of Finance and was established on July 16, 2002 as a result of a merger of...
   - verdict: n

3. [0.5466] आन्तरिक राजस्व विभाग | डाउनलोड
   - https://giwmscdnone.gov.np/media/pdf_upload/2_gsy5n4f.pdf | crawled 2026-10-16 22:37:09.396241+05:45
   - and pamphlets etc. Non-filer rate 33% in VAT Maintain non-filer rate at 10% in VAT and 40% in income tax 66% in income tax 50% decrease in compliance cost Regular progress Optimal uses of modern techn...
   - verdict: n

4. [0.5456] आन्तरिक राजस्व विभाग | डाउनलोड
   - https://giwmscdnone.gov.np/media/pdf_upload/2_gsy5n4f.pdf | crawled 2026-10-16 22:37:09.396241+05:45
   - development fee on behalf of the Motion Picture Development Board. Inland Revenue Department develops policy, plan and programs, and issues directives and guidance to the field offices and monitors th...
   - verdict: n

5. [0.5442] आन्तरिक राजस्व विभाग | None
   - https://ird.gov.np/content/13668/taxpayer-service-and-registration/ | crawled 2026-10-16 22:49:40.661098+05:45
   - करदाता सेवा तथा दर्ता २६ असोज, २०८३ A A नेपालको कर प्रणालीमा करदाता सेवा तथा दर्ता (Taxpayer Service and Registration) आन्तरिक राजस्व विभाग (IRD) तथा मातहतका कार्यालयहरूबाट प्रवाह गरिने प्रमुख आधारभूत...
   - verdict: p

## q17: भन्सार महसुल दर कति छ?

- lang: ne | service: customs | expect: answerable
- recall@k: 100.0% | distinct documents: 1/5 | hit@k: unjudged
- embed 0.000s | query 0.095s

1. [0.7391] भन्सार विभाग | एकीकृत भन्सार महसुल दरबन्दी २०८३।०८४
   - https://giwmscdnone.gov.np/media/files/%E0%A4%8F%E0%A4%95%E0%A5%80%E0%A4%95%E0%A5%83%E0%A4%A4%20%E0%A4%AD%E0%A4%A8%E0%A5%8D%E0%A4%B8%E0%A4%BE%E0%A4%B0%20%E0%A4%AE%E0%A4%B9%E0%A4%B8%E0%A5%81%E0%A4%B2%20%E0%A4%A6%E0%A4%B0%E0%A4%AC%E0%A4%A8%E0%A5%8D%E0%A4%A6%E0%A5%80%20%E0%A5%A8%E0%A5%A6%E0%A5%AE%E0%A5%A9%E0%A5%A4%E0%A5%A6%E0%A5%AE%E0%A5%AA_qv4xx54.pdf | crawled 2026-10-16 23:42:07.041130+05:45 | OCR (text may be unreliable)
   - [2] १ [2] & . Ke 0,00 भाग-०५ ०५०६ १ 0,00 ०५०६ .९०.०० भाग-०६ ०६०१.१०.०० ०६०१.२०.०० ०६०२.१०.०० ०६०२. २०.०० ०६०२. ३०.०० ०६०२. ४०.०० ०६०२.९०.०० ०६०४.२०.०० ०६०४.९०.०० भाग-०७ ०७०४.११.०० ०७०४.१९.०० ०७०४.२१.०...
   - verdict: p

2. [0.7327] भन्सार विभाग | एकीकृत भन्सार महसुल दरबन्दी २०८३।०८४
   - https://giwmscdnone.gov.np/media/files/%E0%A4%8F%E0%A4%95%E0%A5%80%E0%A4%95%E0%A5%83%E0%A4%A4%20%E0%A4%AD%E0%A4%A8%E0%A5%8D%E0%A4%B8%E0%A4%BE%E0%A4%B0%20%E0%A4%AE%E0%A4%B9%E0%A4%B8%E0%A5%81%E0%A4%B2%20%E0%A4%A6%E0%A4%B0%E0%A4%AC%E0%A4%A8%E0%A5%8D%E0%A4%A6%E0%A5%80%20%E0%A5%A8%E0%A5%A6%E0%A5%AE%E0%A5%A9%E0%A5%A4%E0%A5%A6%E0%A5%AE%E0%A5%AA_qv4xx54.pdf | crawled 2026-10-16 23:42:07.041130+05:45 | OCR (text may be unreliable)
   - ०७१ २. ३९.०० ०७१ २.९०.९० ०७१ 2.88.00 ०७१ ३.४०.१० ०७१ ३. ४०.९० ०७१ ३.२०.०० ०७१ ३.९०.१० ०७१ ३.९०.९० भाग-०८ २८७ [2] ट०३ १ 0,00 ०८०३ .९०.०० ०८०४.३ 0,00 ०८०४, ४०.०० ०८०४.४५०.१ [2] ०८०४.५०.२० ०८०४.५०.३० ०८०...
   - verdict: n

3. [0.7288] भन्सार विभाग | एकीकृत भन्सार महसुल दरबन्दी २०८३।०८४
   - https://giwmscdnone.gov.np/media/files/%E0%A4%8F%E0%A4%95%E0%A5%80%E0%A4%95%E0%A5%83%E0%A4%A4%20%E0%A4%AD%E0%A4%A8%E0%A5%8D%E0%A4%B8%E0%A4%BE%E0%A4%B0%20%E0%A4%AE%E0%A4%B9%E0%A4%B8%E0%A5%81%E0%A4%B2%20%E0%A4%A6%E0%A4%B0%E0%A4%AC%E0%A4%A8%E0%A5%8D%E0%A4%A6%E0%A5%80%20%E0%A5%A8%E0%A5%A6%E0%A5%AE%E0%A5%A9%E0%A5%A4%E0%A5%A6%E0%A5%AE%E0%A5%AA_qv4xx54.pdf | crawled 2026-10-16 23:42:07.041130+05:45 | OCR (text may be unreliable)
   - ५.०० ५.०० ५.०० | ¥.00 y.00 | ¥.00 y.00 | ¥.00 ३२.६० | 84.50 34.50 34.50 24.40 24.40 RX. 0 | 84.50 २९.९२ | RSS ४६.९०।| ४६.९० ४६.९० ५.०० ४६.९० ५.०० ५.०० | ¥.00 y.00 | ¥.00 ५.०० ५.०० ५.०० ३२.६० ३२.६० ३२....
   - verdict: n

4. [0.7255] भन्सार विभाग | एकीकृत भन्सार महसुल दरबन्दी २०८३।०८४
   - https://giwmscdnone.gov.np/media/files/%E0%A4%8F%E0%A4%95%E0%A5%80%E0%A4%95%E0%A5%83%E0%A4%A4%20%E0%A4%AD%E0%A4%A8%E0%A5%8D%E0%A4%B8%E0%A4%BE%E0%A4%B0%20%E0%A4%AE%E0%A4%B9%E0%A4%B8%E0%A5%81%E0%A4%B2%20%E0%A4%A6%E0%A4%B0%E0%A4%AC%E0%A4%A8%E0%A5%8D%E0%A4%A6%E0%A5%80%20%E0%A5%A8%E0%A5%A6%E0%A5%AE%E0%A5%A9%E0%A5%A4%E0%A5%A6%E0%A5%AE%E0%A5%AA_qv4xx54.pdf | crawled 2026-10-16 23:42:07.041130+05:45 | OCR (text may be unreliable)
   - २९.९५ २९.९५ ३६. ४२ २९. ९२ २९. ९२ VEO | ४१२.९० VEO | ४१२.९० VEO | ४१२.९० VEO | ४१२.९० VEO | ४१२.९० ४१६.९० | ४२.९० VEO | ४१२.९० २४.३० | २४.३० हरू एवं फिड सप्लिमेन्ट उत्पादन गर्ने उद्योगहरूले पैठारी गर्न...
   - verdict: p

5. [0.7239] भन्सार विभाग | एकीकृत भन्सार महसुल दरबन्दी २०८३।०८४
   - https://giwmscdnone.gov.np/media/files/%E0%A4%8F%E0%A4%95%E0%A5%80%E0%A4%95%E0%A5%83%E0%A4%A4%20%E0%A4%AD%E0%A4%A8%E0%A5%8D%E0%A4%B8%E0%A4%BE%E0%A4%B0%20%E0%A4%AE%E0%A4%B9%E0%A4%B8%E0%A5%81%E0%A4%B2%20%E0%A4%A6%E0%A4%B0%E0%A4%AC%E0%A4%A8%E0%A5%8D%E0%A4%A6%E0%A5%80%20%E0%A5%A8%E0%A5%A6%E0%A5%AE%E0%A5%A9%E0%A5%A4%E0%A5%A6%E0%A5%AE%E0%A5%AA_qv4xx54.pdf | crawled 2026-10-16 23:42:07.041130+05:45 | OCR (text may be unreliable)
   - १३ १३ १३ १३ 18.985 198.95 48.86 48.86 48.86 48.86 ५.०० | ए.०० ५.०० | ए.०० ५.०० | ए.०० ५.०० | ए.०० ५.०० | ए.०० ५.०० | ए.०० ५.०० | ए.०० ५.०० | ए.०० ५.०० | ए.०० 18.985 198.95 48.86 48.86 48.86 48.86 २४.३...
   - verdict: n

## q18: How do I register a private limited company in Nepal?

- lang: en | service: company_registration | expect: thin
- recall@k: 100.0% | distinct documents: 5/5 | hit@k: unjudged
- embed 0.000s | query 0.090s

1. [0.6122] अध्यागमन विभाग | ऐन
   - https://immigration.gov.np/download-notice-file/Notices-202605082106078473.pdf | crawled 2026-10-16 19:15:09.311153+05:45
   - as prescribed. 69. Notice to be provided of establishment of Enterprise: (1) If any Enterprise is to be established or constructed or expanded in any building or land, the Proprietor shall submit the...
   - verdict: n

2. [0.6077] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 2
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%B0%E0%A4%BE%E0%A4%B7%E0%A5%8D%E0%A4%9F%E0%A5%8D%E0%A4%B0%E0%A4%BF%E0%A4%AF%20%E0%A4%B8%E0%A5%8D%E0%A4%9F%E0%A4%BE%E0%A4%B0%E0%A5%8D%E0%A4%9F%E0%A4%85%E0%A4%AA%20%E0%A4%89%E0%A4%A6%E0%A5%8D%E0%A4%AF%E0%A4%AE%20%E0%A4%A8%E0%A5%80%E0%A4%A4%E0%A4%BF%2C%20%E0%A5%A8%E0%A5%A6%E0%A5%AE%E0%A5%A7_aowvofl.pdf | crawled 2026-10-17 00:35:57.965414+05:45
   - investment from non-resident Nepalese will be attracted, and amendments will be made to the relevant laws to facilitate the entry of such enterprises into the capital market. 23 11.6.1 The current min...
   - verdict: n

3. [0.5995] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | 12
   - https://giwmscdnone.gov.np/media/pdf_upload/DOC1a0_lstm0vc.pdf | crawled 2026-10-16 22:51:02.551509+05:45 | OCR (text may be unreliable)
   - 10. H. 12. AD of Nations © wise छै Singhaurost, Government of Nepal Ministry of Home affairs DEPARTMENT OF NATIONAL ID AND CIVIL REGISTRATION Singh Durbar, Kathmandu Request for Bids A local firm to m...
   - verdict: n

4. [0.5992] गृह मन्त्रालय | Directive_on_Targeted_Financial_Sanctions_on_Terrorist_Financing_Proliferation_Financing_December_2025(1).pdf
   - https://moha.gov.np/assets/2/Directive_on_Targeted_Financial_Sanctions_on_Terrorist_Financing_Proliferation_Financing_December_2025%281%29.pdf/file | crawled 2026-10-16 19:13:26.159555+05:45 | OCR (text may be unreliable)
   - petson, group, or entity should be designated pursuant to Chapter—6B. of the Act and have their assets or funds frozen, the Ministry of Home Affairs shall submit a proposal to the Government of Nepal...
   - verdict: n

5. [0.5955] कन्सुलर सेवा विभाग | कन्सुलर हातेपुस्तिका PDF
   - https://giwmscdnone.gov.np/media/files/Protocol%20and%20Consular%20Handbook-2024%20(1)_7fgiprz_inecjqi.pdf | crawled 2026-10-16 19:11:16.665666+05:45
   - and their dependent family members. In Nepal civil registration (registration of birth, marriage, divorce, death, etc.) certificates are issued by Local Registration Offices as known as Gaonpalika (Ru...
   - verdict: n

## q19: मेरो नगरपालिकामा जन्मदर्ता कसरी गर्ने?

- lang: ne | service: birth_registration | expect: answerable
- recall@k: 100.0% | distinct documents: 4/5 | hit@k: unjudged
- embed 0.000s | query 0.100s

1. [0.6510] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | 9
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%9C%E0%A4%A8%E0%A5%8D%E0%A4%AE%20%E0%A4%A6%E0%A4%B0%E0%A5%8D%E0%A4%A4%E0%A4%BE%20%E0%A4%B8%E0%A4%AE%E0%A5%8D%E0%A4%AC%E0%A4%A8%E0%A5%8D%E0%A4%A7%E0%A4%AE%E0%A4%BE_2kaczap.pdf | crawled 2026-10-16 22:55:02.652057+05:45 | OCR (text may be unreliable)
   - पत्र संख्या :-८) 6८/0९७१ प्राप्त पत्र संख्या र मिति :- छ सिंहदरबार, बिषय: जन्म दर्ता सम्बन्धमा | श्री स्थानीय तह सबै । घटना दर्तालाई व्यवस्थित बनाउन जन्म, मृत्यु तथा अन्य घटना (दर्ता गर्ने) ऐन, २०३३ र...
   - verdict: r

2. [0.6440] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | 5
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%AA%E0%A4%B0%E0%A4%BF%E0%A4%AA%E0%A4%A4%E0%A5%8D%E0%A4%B0_sxhug8d.pdf | crawled 2026-10-16 22:55:32.679762+05:45 | OCR (text may be unreliable)
   - स्थायी ठेगाना राखी जन्म दर्ता गरिदिने । २. विवाह अघि बच्चा जन्म भएको एकल महिलाले विवाह गरी पतिको ठेगानामा सँगै बसेको अवस्थामा आमा सूचक भइ बच्चा जन्मदा कायम भएको आमाको थर राखी हालको स्थायी ठेगानामा जन्...
   - verdict: r

3. [0.6308] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | 5
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%AA%E0%A4%B0%E0%A4%BF%E0%A4%AA%E0%A4%A4%E0%A5%8D%E0%A4%B0_sxhug8d.pdf | crawled 2026-10-16 22:55:32.679762+05:45 | OCR (text may be unreliable)
   - स्थायी ठेगानामा दर्ता नभएको एकिन गरी आमाको हालको स्थायी ठेगानामा जन्म दर्ता गरिदिने । कानून बमोजिम कारागारमा सजाय भोगिरहेका महिलाबाट जन्म भएको बच्चाको जन्म दर्ता गर्दा कारागार कार्यालय प्रमुखबाट सूचना...
   - verdict: p

4. [0.6290] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | None
   - https://giwmscdnone.gov.np/media/pdf_upload/Annual_2079_80_fu5qvhn.pdf | crawled 2026-10-17 00:16:06.659343+05:45 | OCR (text may be unreliable)
   - निःशुल्क: १६६०१९६६६६ ईमेल : info@donidcr.gov.np वेवसाईट: https://donider.gov.np जस्ता व्यक्तिगत घटना घटेको ३५ दिन मित्र नि.शुल्क रुपमा वडा कार्यालयमा दर्ता गरौं र गराऔं जन्म दर्ता गराउँदा चाहिने कागजा...
   - verdict: r

5. [0.6281] राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग | None
   - https://giwmscdnone.gov.np/media/pdf_upload/Annual_2078_79_dfosnje.pdf | crawled 2026-10-17 00:15:56.972905+05:45 | OCR (text may be unreliable)
   - प्रमाणका आधारमा आमाले माईती तर्फको थर ठेगाना राखेर आमाको माईती रहेको वडामा जन्म दर्ता गराउन सकिन्छ। १५. बाल विवाह वा बहुविवाहबाट बच्चा जन्मिएमा जन्म दर्ता कसरी गर्ने? मुलुकी देवानी संहिता, २०७४ बमोजिम...
   - verdict: p

## q20: राहदानी विभागको कार्यालय कहाँ छ र सम्पर्क नम्बर के हो?

- lang: ne | service: office_contact | expect: thin
- recall@k: 100.0% | distinct documents: 3/5 | hit@k: unjudged
- embed 0.000s | query 0.087s

1. [0.7036] राहदानी विभाग | MRP Offline Application Form
   - https://verification1.nepalpassport.gov.np/uploads/g_Q6z_W_Hj_Ic_DQM_Oqn_Guq_G_Tz_Npa_ZXJYNC_meta_Zm9yb_T_It_NG_12_Mi0x_Ln_Bk_Zg_0cffb4c683.pdf | crawled 2026-10-16 18:56:32.221375+05:45 | OCR (text may be unreliable)
   - YEARAT MONTH/Afeat = DAY/fat 11. Address/SaTaT 11A. District/fsreat * [ 118. Munici ait | 11C. Ward No. VDC IT TE से * वडा नं. 11D. Town/Village [ 116. House No. fo । टोल/गाउ * घर न 12. Email/saa 13....
   - verdict: n

2. [0.7001] राहदानी विभाग | राहदानी नियमावली, २०७७
   - https://verification1.nepalpassport.gov.np/uploads/_3d4c0b22b2.pdf | crawled 2026-10-16 18:56:41.890468+05:45 | OCR (text may be unreliable)
   - 110. Town/Village 11E. House No. टोल/गाउँ * घर नं 12. Email/zaa a 13. Phone 140./फोन नं. 14. Next of Kin/atva परेमा खबर गर्ने नि 146. Fullname/ATy, बर * 148. &,007855/रेगाना 140. District * 14D. Rural...
   - verdict: n

3. [0.6995] राहदानी विभाग | राहदानी नियमावली, २०७७-१
   - https://verification1.nepalpassport.gov.np/uploads/13_xlv20s9_cc8d8e6054.pdf | crawled 2026-10-16 18:56:38.084833+05:45 | OCR (text may be unreliable)
   - 9. Place 0115506/जारी भएको स्थान * 10 National Identity No. /aftea परिचयपत्र नं. 11. Latest Passport or Travel Document No . s Pos i o / 11A. Date of Issue /.0./जारी भएको मिति इ.सं. पछिल्लो राहदानी वा...
   - verdict: n

4. [0.6979] राहदानी विभाग | राहदानी नियमावली, २०७७
   - https://verification1.nepalpassport.gov.np/uploads/_3d4c0b22b2.pdf | crawled 2026-10-16 18:56:41.890468+05:45 | OCR (text may be unreliable)
   - 17B. Address/34Tar 17C. Province/ प्रदेश | 17D. Districtiirear * 17६, Rural Municipality/Municipality 1177 Ward No. [ गाउँ/ नगर पालिका ४ बडा नं 17G. Street/Village 17H. House No, सडक/गाउँ + घर न 18. E...
   - verdict: n

5. [0.6945] राहदानी विभाग | राहदानी नियमावली, २०७७
   - https://verification1.nepalpassport.gov.np/uploads/_3d4c0b22b2.pdf | crawled 2026-10-16 18:56:41.890468+05:45 | OCR (text may be unreliable)
   - 120. Rural Municipality/Municipality 12D. Ward No. गाउँ/नगर पालिका * Po बडा न" | 12६. Street/Village | 12F. House No. at a) सद्घक/गाडँ * 13. ६118//इमेल 14. Phone Nola नं 15. Rank/ श्रेणी 16. Special P...
   - verdict: n

## q21: खानेपानी धाराको जडान कसरी गर्ने?

- lang: ne | service: water_connection | expect: not-in-corpus
- recall@k: 100.0% | distinct documents: 3/5 | hit@k: unjudged
- embed 0.000s | query 0.086s

1. [0.5476] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 3
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%B0%E0%A4%BE%E0%A4%B7%E0%A5%8D%E0%A4%9F%E0%A5%8D%E0%A4%B0%E0%A4%BF%E0%A4%AF%20%E0%A4%96%E0%A4%BE%E0%A4%A8%E0%A5%87%E0%A4%AA%E0%A4%BE%E0%A4%A8%E0%A5%80%2C%20%E0%A4%B8%E0%A4%B0%E0%A4%B8%E0%A4%AB%E0%A4%BE%E0%A4%87%20%E0%A4%A4%E0%A4%A5%E0%A4%BE%20%E0%A4%B8%E0%A5%8D%E0%A4%B5%E0%A4%9A%E0%A5%8D%E0%A4%9B%E0%A4%A4%E0%A4%BE%20%E0%A4%A8%E0%A5%80%E0%A4%A4%E0%A4%BF%2C%20%E0%A5%A8%E0%A5%A6%E0%A5%AE%E0%A5%A6_2vei9k2.pdf | crawled 2026-10-17 01:17:18.934299+05:45 | OCR (text may be unreliable)
   - निकायहरूसँग समन्वयात्मक कार्यक्रमहरू सञ्चालन गरिनेछ। ५.६.२०. आधारभूतस्तरको खानेपानी सेवा उपलब्ध गराउन वित्तीय जनसहभागिता अनिवार्य गरिने छैन। स्थानीय तहले कार्यविधि तयार गरी खानेपानी तथा सरसफाइ प्रणाली...
   - verdict: p

2. [0.5426] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 3
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%B0%E0%A4%BE%E0%A4%B7%E0%A5%8D%E0%A4%9F%E0%A5%8D%E0%A4%B0%E0%A4%BF%E0%A4%AF%20%E0%A4%96%E0%A4%BE%E0%A4%A8%E0%A5%87%E0%A4%AA%E0%A4%BE%E0%A4%A8%E0%A5%80%2C%20%E0%A4%B8%E0%A4%B0%E0%A4%B8%E0%A4%AB%E0%A4%BE%E0%A4%87%20%E0%A4%A4%E0%A4%A5%E0%A4%BE%20%E0%A4%B8%E0%A5%8D%E0%A4%B5%E0%A4%9A%E0%A5%8D%E0%A4%9B%E0%A4%A4%E0%A4%BE%20%E0%A4%A8%E0%A5%80%E0%A4%A4%E0%A4%BF%2C%20%E0%A5%A8%E0%A5%A6%E0%A5%AE%E0%A5%A6_2vei9k2.pdf | crawled 2026-10-17 01:17:18.934299+05:45 | OCR (text may be unreliable)
   - (Conjunctive Use) आदिबाट सेवा बिस्तार गरिनेछ | ङ) पानीको किफायती र समुचित प्रयोगलाई प्रोत्साहन गर्न सचेतनासम्बन्धी कार्यक्रम सञ्चालन गरिनेछ। च) पानीको महत्तम उपयोगलाई प्रवर्धन गर्ने गरी खानेपानीको महस...
   - verdict: p

3. [0.5419] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 2
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%A8%E0%A5%87%E0%A4%AA%E0%A4%BE%E0%A4%B2%20%E0%A4%B8%E0%A4%B0%E0%A4%95%E0%A4%BE%E0%A4%B0%E0%A4%95%E0%A5%8B%20%E0%A4%A8%E0%A5%80%E0%A4%A4%E0%A4%BF%20%E0%A4%A4%E0%A4%A5%E0%A4%BE%20%E0%A4%95%E0%A4%BE%E0%A4%B0%E0%A5%8D%E0%A4%AF%E0%A4%95%E0%A5%8D%E0%A4%B0%E0%A4%AE%20%E0%A5%A8%E0%A5%A6%E0%A5%AD%E0%A5%AF-%E0%A5%AE%E0%A5%A6_ltzq3in.pdf | crawled 2026-10-17 00:57:58.316741+05:45 | OCR (text may be unreliable)
   - बिछ्याउन सुरु गरिनेछ | पानीको सतह तथा भूमिगत स्रोत संरक्षण गर्दै जनतालाई खानेपानी आपूर्तिको दिगो व्यवस्था मिलाइनेछ N काठमाडौं उपत्यकाभित्रका धार [मलाइनछ। काठमाडौं C जला संरक्षण गर्दै खानेपानी आपूर्ति...
   - verdict: n

4. [0.5338] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 3
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%B0%E0%A4%BE%E0%A4%B7%E0%A5%8D%E0%A4%9F%E0%A5%8D%E0%A4%B0%E0%A4%BF%E0%A4%AF%20%E0%A4%96%E0%A4%BE%E0%A4%A8%E0%A5%87%E0%A4%AA%E0%A4%BE%E0%A4%A8%E0%A5%80%2C%20%E0%A4%B8%E0%A4%B0%E0%A4%B8%E0%A4%AB%E0%A4%BE%E0%A4%87%20%E0%A4%A4%E0%A4%A5%E0%A4%BE%20%E0%A4%B8%E0%A5%8D%E0%A4%B5%E0%A4%9A%E0%A5%8D%E0%A4%9B%E0%A4%A4%E0%A4%BE%20%E0%A4%A8%E0%A5%80%E0%A4%A4%E0%A4%BF%2C%20%E0%A5%A8%E0%A5%A6%E0%A5%AE%E0%A5%A6_2vei9k2.pdf | crawled 2026-10-17 01:17:18.934299+05:45 | OCR (text may be unreliable)
   - च) स्रोत वरिपरी हरियाली कायम गरिनेछ र स्रोत परिसरलाई प्रदूषणमुक्त बनाईनेछ। ५,.६.२. खानेपानी आपूर्ति गर्न जलाधारहरूको पहिचान गरी यस्ता क्षेत्रहरूको विशेष संरक्षण र विकास बकप गर्दै सम्भाव्य देखिएका स्था...
   - verdict: n

5. [0.5329] प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय | 3
   - https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%A8%E0%A5%87%E0%A4%AA%E0%A4%BE%E0%A4%B2%20%E0%A4%B8%E0%A4%B0%E0%A4%95%E0%A4%BE%E0%A4%B0%E0%A4%95%E0%A5%8B%20%E0%A4%A8%E0%A5%80%E0%A4%A4%E0%A4%BF%20%E0%A4%A4%E0%A4%A5%E0%A4%BE%20%E0%A4%95%E0%A4%BE%E0%A4%B0%E0%A5%8D%E0%A4%AF%E0%A4%95%E0%A5%8D%E0%A4%B0%E0%A4%AE%20%E0%A5%A8%E0%A5%A6%E0%A5%AD%E0%A5%A8-%E0%A5%AD%E0%A5%A9_anfoi7o.pdf | crawled 2026-10-17 00:59:28.381608+05:45 | OCR (text may be unreliable)
   - गराउँने गरी खानेपानी तथा सरसफाइका कार्यक्रमहरु सञ्चालन गरिनेछन् । तराई- मधेशका सवै गाउँ वस्तीहरुमा आर्सेनिकमुक्त खानेपानी सेवा सुनिश्चित गर्न आर्सेनिक निवारण खानेपानी आयोजना सञ्चालन गरिनेछ । मेलम्ची ख...
   - verdict: n
