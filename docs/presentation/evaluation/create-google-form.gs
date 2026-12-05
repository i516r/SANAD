/**
 * ينشئ نموذج تقييم SANAD في Google Forms تلقائيًا، مع جدول Google Sheets تُجمع فيه الردود.
 * طريقة التشغيل: script.google.com ← New project ← الصق هذا الكود ← Run (createSanadForm).
 * بعد التشغيل: افتح Execution log لرابط النموذج ورابط التعديل.
 */
function createSanadForm() {
  const form = FormApp.create('نموذج تقييم نظام SANAD');
  form.setDescription(
    'المستشار الذكي لإدارة المشاريع المبني على تقنية الاسترجاع المعزز بالتوليد (RAG).\n' +
    'يقيس هذا النموذج جودة إجابات النظام وموثوقيتها وسهولة استخدامه وفائدته لمديري المشاريع، بعد تجربتك له بأسئلة حقيقية.\n' +
    'المدة: نحو 5 دقائق. تُستخدم البيانات لأغراض البحث الأكاديمي فقط وبسرية تامة.\n' +
    'جامعة الأمير سطام بن عبدالعزيز');
  form.setProgressBar(true);
  form.setShowLinkToRespondAgain(false);
  form.setConfirmationMessage('شكرًا لك! تم استلام تقييمك، ويساعدنا رأيك على تطوير SANAD.');

  // ---------- القسم 1: بيانات المقيّم ----------
  form.addSectionHeaderItem().setTitle('بيانات المقيّم');
  form.addTextItem().setTitle('الاسم (اختياري)');
  form.addMultipleChoiceItem().setTitle('المسمى الوظيفي')
    .setChoiceValues(['مدير مشروع', 'مدير برامج / محافظ', 'عضو مكتب إدارة المشاريع (PMO)', 'عضو هيئة تدريس',
                      'مطوّر برمجيات', 'محلل أعمال', 'طالب'])
    .showOtherOption(true).setRequired(true);
  form.addTextItem().setTitle('جهة العمل').setRequired(true);
  form.addMultipleChoiceItem().setTitle('قطاع جهة العمل')
    .setChoiceValues(['حكومي', 'خاص', 'أكاديمي', 'غير ربحي']).showOtherOption(true).setRequired(true);
  form.addMultipleChoiceItem().setTitle('سنوات الخبرة في إدارة المشاريع')
    .setChoiceValues(['أقل من سنة', '1 – 3', '4 – 7', '8 – 12', 'أكثر من 12']).setRequired(true);
  form.addCheckboxItem().setTitle('الشهادات المهنية')
    .setChoiceValues(['PMP', 'PMI-ACP', 'PRINCE2', 'CAPM', 'لا يوجد']).showOtherOption(true);
  form.addMultipleChoiceItem().setTitle('كم مرة تستخدم أدوات الذكاء الاصطناعي في عملك؟')
    .setChoiceValues(['لا أستخدمها', 'نادرًا', 'أحيانًا', 'غالبًا', 'يوميًا']).setRequired(true);

  // ---------- القسم 2: محاور التقييم (شبكة ليكرت خماسية) ----------
  const scale = ['غير موافق بشدة', 'غير موافق', 'محايد', 'موافق', 'موافق بشدة'];
  const axes = [
    ['جودة الإجابات ودقتها', [
      'الإجابات ذات صلة مباشرة بالسؤال',
      'المعلومات صحيحة ومتوافقة مع ممارسات إدارة المشاريع (PMBOK)',
      'الإجابات واضحة ومنظمة (عناوين، جداول، خطوات)',
      'الإجابات مكتملة وتغطي الجوانب الأساسية',
      'الإجابات عملية ويمكن تطبيقها في مشروع حقيقي']],
    ['المصادر والموثوقية', [
      'المصادر المعروضة مرتبطة فعلًا بمحتوى الإجابة',
      'مقتطفات المصادر ساعدتني على التحقق من الإجابة',
      'لم ألاحظ معلومات مختلقة أو غير مدعومة',
      'دروس المشاريع الحقيقية أضافت قيمة للإجابة',
      'أثق في الاعتماد على إجابات النظام']],
    ['سهولة الاستخدام والواجهة', [
      'إنشاء الحساب وتسجيل الدخول سهل',
      'الواجهة واضحة ومرتبة',
      'سرعة ظهور الإجابة مناسبة',
      'دعم اللغة العربية بجودة عالية',
      'إدارة المحادثات سهلة']],
    ['الفائدة لمدير المشروع', [
      'يوفر وقتًا مقارنة بالبحث اليدوي في المراجع',
      'يساعدني على اتخاذ قرارات أفضل',
      'يغطي موضوعات إدارة المشاريع التي أحتاجها',
      'أنوي استخدامه في عملي مستقبلًا',
      'أوصي زملائي باستخدامه']],
  ];
  axes.forEach(([title, rows], i) => {
    form.addPageBreakItem().setTitle(`المحور ${i + 1}: ${title}`)
      .setHelpText('اختر درجة موافقتك على كل عبارة.');
    form.addGridItem().setTitle(title).setRows(rows).setColumns(scale).setRequired(true);
  });

  // ---------- القسم 3: التقييم العام ----------
  form.addPageBreakItem().setTitle('التقييم العام');
  form.addScaleItem().setTitle('بشكل عام، كم تقيّم نظام SANAD؟')
    .setBounds(1, 5).setLabels('ضعيف', 'ممتاز').setRequired(true);
  form.addMultipleChoiceItem()
    .setTitle('مقارنةً بأدوات الذكاء الاصطناعي العامة ، فإن SANAD في مجال إدارة المشاريع:')
    .setChoiceValues(['أسوأ بكثير', 'أسوأ', 'مماثل', 'أفضل', 'أفضل بكثير']).setRequired(true);
  form.addScaleItem().setTitle('ما احتمال أن توصي بـ SANAD لزميل؟')
    .setBounds(0, 10).setLabels('مستبعد جدًا', 'مرجح جدًا').setRequired(true);

  // ---------- القسم 4: ملاحظات ----------
  form.addPageBreakItem().setTitle('ملاحظات وآراء');
  form.addParagraphTextItem().setTitle('أبرز نقاط القوة في النظام');
  form.addParagraphTextItem().setTitle('أبرز ما يحتاج إلى تحسين');
  form.addParagraphTextItem().setTitle('ميزات تقترح إضافتها');

  // جدول الردود
  const sheet = SpreadsheetApp.create('ردود تقييم SANAD');
  form.setDestination(FormApp.DestinationType.SPREADSHEET, sheet.getId());

  Logger.log('رابط النموذج للمقيّمين: ' + form.getPublishedUrl());
  Logger.log('رابط التعديل: ' + form.getEditUrl());
  Logger.log('جدول الردود: ' + sheet.getUrl());
}
