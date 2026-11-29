// English / Arabic. English text is the key; Arabic is looked up, so a missing translation falls back to English.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

export type Lang = 'en' | 'ar';

const AR: Record<string, string> = {
  // navigation
  'Overview': 'نظرة عامة', 'Sales': 'المبيعات', 'Forecasts': 'التوقعات', 'Inventory actions': 'إجراءات المخزون',
  'Customers': 'العملاء', 'AI assistant': 'المساعد الذكي', 'Upload data': 'رفع البيانات', 'Settings': 'الإعدادات',
  'Admin': 'الإدارة', 'Log out': 'تسجيل الخروج', 'From data to decisions': 'من البيانات إلى القرارات',
  // auth
  'Welcome back': 'أهلاً بعودتك', 'Log in to your store': 'سجّل الدخول إلى متجرك', 'Email': 'البريد الإلكتروني',
  'Password': 'كلمة المرور', 'Enter your email': 'اكتب بريدك الإلكتروني', 'Enter your password': 'اكتب كلمة المرور',
  'Remember me': 'تذكرني', 'Forgot password?': 'نسيت كلمة المرور؟', 'Log in': 'تسجيل الدخول',
  "Don't have an account?": 'ليس لديك حساب؟', 'Create an account': 'أنشئ حساباً', 'Show': 'إظهار', 'Hide': 'إخفاء',
  'Know what to restock, discount and promote.': 'اعرف ماذا تطلب وماذا تخفّض وماذا تروّج.',
  'AI decision support for retail and e-commerce SMEs in Egypt.': 'دعم قرارات بالذكاء الاصطناعي للمحلات والمتاجر الإلكترونية الصغيرة والمتوسطة في مصر.',
  '13-week demand forecasts, Ramadan and Eid included': 'توقعات الطلب لـ 13 أسبوعاً تشمل رمضان والأعياد',
  'Restock quantities by supplier and order day': 'كميات الطلب لكل مورد ويوم الطلب',
  'Customer groups and who to contact this week': 'شرائح العملاء ومن تتواصل معه هذا الأسبوع',
  'Create your account': 'أنشئ حسابك', 'Start free. Upgrade any time.': 'ابدأ مجاناً وطوّر خطتك في أي وقت.',
  'Full name': 'الاسم بالكامل', 'Store name': 'اسم المتجر', 'Business type': 'نوع النشاط', 'Phone': 'الهاتف',
  'Confirm password': 'تأكيد كلمة المرور', 'Plan': 'الخطة', 'Create account': 'إنشاء الحساب',
  'Already have an account?': 'لديك حساب بالفعل؟', 'Passwords do not match.': 'كلمتا المرور غير متطابقتين.',
  'Set up your store in 3 minutes.': 'جهّز متجرك في 3 دقائق.', 'Upload your sales file': 'ارفع ملف المبيعات',
  'Get your first recommendations': 'احصل على أول توصيات', 'month': 'شهرياً',
  // overview
  'Good morning': 'صباح الخير', 'Good afternoon': 'مساء الخير', 'Good evening': 'مساء الخير',
  'Data up to {date} · plan for the next 13 weeks': 'البيانات حتى {date} · خطة الـ 13 أسبوعاً القادمة',
  "Upload this week's sales": 'ارفع مبيعات هذا الأسبوع', 'Sales growth, {period}': 'نمو المبيعات، {period}',
  'Units {v} on last year': 'الكميات {v} مقارنة بالعام الماضي', 'Gross margin': 'هامش الربح الإجمالي',
  'Last 12 months': 'آخر 12 شهراً', 'Stock value at cost': 'قيمة المخزون بالتكلفة',
  '{v}% unsold for 90 days': '{v}% لم يُبع منذ 90 يوماً', 'Purchase plan this week': 'خطة الشراء هذا الأسبوع',
  '{p} products · {s} suppliers': '{p} منتج · {s} مورد', 'Units sold per week and forecast': 'الكميات المباعة أسبوعياً والتوقع',
  'Store total · {model}': 'إجمالي المتجر · {model}', 'Restock urgently': 'طلب عاجل', 'View all {n} →': 'عرض الكل ({n}) ←',
  'Product': 'المنتج', 'Left': 'المتبقي', 'Order': 'الطلب', 'wk': 'أسبوع',
  '{event} starts {date}.': '{event} يبدأ {date}.', '{cats} are forecast to rise.': 'متوقع زيادة: {cats}.',
  'Orders with long lead times must go out this week.': 'الطلبات من الموردين ذوي فترات التوريد الطويلة يجب أن تُرسل هذا الأسبوع.',
  'Actual': 'الفعلي', 'Forecast': 'التوقع', 'Today': 'اليوم',
  // actions
  'Restock – urgent': 'طلب عاجل', 'Restock': 'إعادة طلب', 'Promote': 'ترويج', 'Discount – overstock': 'خصم – مخزون زائد',
  'Clear – dead stock': 'تصفية – مخزون راكد', 'No action': 'لا إجراء', 'Discount overstock': 'خصم المخزون الزائد',
  'Clear dead stock': 'تصفية المخزون الراكد', '{v} profit at risk': '{v} ربح معرّض للخطر',
  'Order on supplier day': 'اطلب في يوم المورد', 'Rising before the season': 'يزيد قبل الموسم', '{v} cash tied up': '{v} أموال مجمّدة',
  '{v} at cost': '{v} بالتكلفة',
  // inventory
  'Every product checked against forecast, stock, lead time and margin': 'كل منتج تمت مراجعته مقابل التوقع والمخزون وفترة التوريد والهامش',
  'Export purchase plan': 'تصدير خطة الشراء', 'Export all': 'تصدير الكل', 'In stock': 'المخزون', 'Weeks left': 'أسابيع متبقية',
  'Delivery': 'التوريد', 'Supplier · day': 'المورد · اليوم', 'Why': 'السبب', 'Search products': 'ابحث عن منتج',
  'Discount': 'الخصم', 'Cash tied': 'أموال مجمدة', 'Page {p} of {n}': 'صفحة {p} من {n}', 'Previous': 'السابق', 'Next': 'التالي',
  'Purchase plan by supplier': 'خطة الشراء حسب المورد', 'Order date': 'تاريخ الطلب', 'Arrives': 'الوصول', 'Products': 'المنتجات',
  'Urgent': 'عاجل', 'Value at cost': 'القيمة بالتكلفة', 'Supplier': 'المورد', 'Nothing here right now.': 'لا يوجد شيء هنا حالياً.',
  // forecasts
  'Weekly demand for the next 13 weeks, to {date}': 'الطلب الأسبوعي للـ 13 أسبوعاً القادمة حتى {date}',
  'Export to Excel': 'تصدير إلى Excel', 'Store total': 'إجمالي المتجر', 'Units sold per week: actual and forecast': 'الكميات المباعة أسبوعياً: الفعلي والتوقع',
  'Forecast error on test weeks (WAPE): {v}%, {model}': 'خطأ التوقع في أسابيع الاختبار (WAPE): {v}%، {model}',
  'By category': 'حسب القسم', 'Category': 'القسم', 'Last 13 weeks': 'آخر 13 أسبوعاً', 'Next 13 weeks': 'الـ 13 أسبوعاً القادمة',
  'Change': 'التغيير', 'Model': 'النموذج', 'Coming seasons': 'المواسم القادمة', 'expected date': 'تاريخ متوقع',
  // customers
  '{n} registered customers grouped by recency, frequency and spend (RFM + K-Means)': '{n} عميل مسجل مقسمين حسب حداثة الشراء وتكراره وقيمته (RFM + K-Means)',
  'Export contact list': 'تصدير قائمة التواصل', 'Call {n} high-value customers this week.': 'اتصل بـ {n} من كبار العملاء هذا الأسبوع.',
  'They are in the top 10% by spend but have not ordered for over 6 months.': 'هم من أعلى 10% إنفاقاً ولم يطلبوا منذ أكثر من 6 أشهر.',
  'Contact this week': 'تواصل هذا الأسبوع', 'Customer': 'العميل', 'Segment': 'الشريحة', 'Last order': 'آخر طلب', 'Orders': 'الطلبات',
  'Favourite category': 'القسم المفضل', 'Suggested action': 'الإجراء المقترح', 'Channel': 'القناة', 'today': 'اليوم',
  '{n} days': '{n} يوم', 'All segments': 'كل الشرائح', 'High-value lapsed': 'عميل مهم متوقف', 'Offer': 'عرض مقترح',
  'Champions': 'الأبطال', 'Loyal customers': 'العملاء الأوفياء', 'New & occasional': 'جدد وعرضيون', 'At risk': 'معرضون للفقد', 'Lost': 'مفقودون',
  'Reward': 'كافئ', 'Grow': 'نمِّ', 'Second order': 'الطلب الثاني', 'Win back': 'استرجع', 'Reactivate (low cost)': 'أعد التنشيط (بتكلفة منخفضة)',
  'Call personally': 'اتصال شخصي',
  // assistant
  'Ask about your sales, stock and customers in Arabic or English': 'اسأل عن مبيعاتك ومخزونك وعملائك بالعربي أو الإنجليزي',
  'New chat': 'محادثة جديدة', 'Ask in English or Arabic…': 'اسأل بالعربي أو الإنجليزي…', 'Send': 'إرسال',
  'What should I order this week?': 'أطلب إيه الأسبوع ده؟', 'Which products need a discount?': 'إيه المنتجات اللي محتاجة خصم؟',
  'Who should I call today?': 'مين العملاء اللي أكلمهم النهارده؟', 'Which categories grow before Ramadan?': 'إيه الأقسام اللي هتزيد قبل رمضان؟',
  'Source: {s}': 'المصدر: {s}', 'Thinking…': 'جاري التفكير…',
  // upload
  'Add your latest sales so forecasts and recommendations stay up to date': 'أضف أحدث مبيعاتك لتبقى التوقعات والتوصيات محدّثة',
  'Drag your file here, or': 'اسحب الملف هنا، أو', 'browse': 'تصفّح',
  'POS export (.xlsx), online-store export (.csv) or a Decisionai template · Arabic or English · up to 50 MB': 'تقرير نقاط البيع (.xlsx) أو تصدير المتجر الإلكتروني (.csv) أو قالب Decisionai · عربي أو إنجليزي · حتى 50 ميجابايت',
  'Cleaning report: {f}': 'تقرير التنظيف: {f}', 'Clean lines': 'سطور نظيفة', 'Issues fixed': 'مشكلات تم إصلاحها', 'Net sales': 'صافي المبيعات',
  'What the system fixed': 'ما أصلحه النظام', 'Count': 'العدد', 'Recent uploads': 'آخر الملفات', 'File': 'الملف', 'Date': 'التاريخ', 'Status': 'الحالة',
  'Uploading and cleaning…': 'جاري الرفع والتنظيف…', 'Analysing…': 'جاري التحليل…', 'analysed': 'تم التحليل', 'processing': 'قيد التحليل',
  'failed': 'فشل', 'saved': 'تم الحفظ', 'Templates': 'القوالب',
  'After each upload the models update forecasts, segments and recommendations automatically.': 'بعد كل رفع تحدّث النماذج التوقعات والشرائح والتوصيات تلقائياً.',
  'Total matches the POS report': 'الإجمالي مطابق لتقرير نقاط البيع',
  'Start by uploading your product list, then your stock and sales.': 'ابدأ برفع قائمة المنتجات ثم المخزون والمبيعات.',
  // settings
  'Store, language, appearance and notifications': 'المتجر واللغة والمظهر والإشعارات', 'Save changes': 'حفظ التغييرات', 'Saved.': 'تم الحفظ.',
  'Store': 'المتجر', 'Currency': 'العملة', 'Week ends on': 'نهاية الأسبوع', 'City': 'المدينة', 'Language and appearance': 'اللغة والمظهر',
  'Language': 'اللغة', 'Dark mode': 'الوضع الداكن', 'Notifications': 'الإشعارات', 'Urgent restock alerts': 'تنبيهات الطلب العاجل',
  'Weekly purchase plan by email': 'خطة الشراء الأسبوعية بالبريد', 'High-value customer alerts': 'تنبيهات كبار العملاء',
  'Season reminders (Ramadan, Eid, school)': 'تذكير بالمواسم (رمضان، العيد، المدارس)',
  // admin
  'Admin dashboard': 'لوحة الإدارة', 'Users, data uploads and AI model health': 'المستخدمون ورفع البيانات وصحة نماذج الذكاء الاصطناعي',
  'Retrain models now': 'أعد تدريب النماذج الآن', 'Retraining started. Results update in a few minutes.': 'بدأت إعادة التدريب. ستتحدث النتائج خلال دقائق.',
  'baseline {v}%': 'خط الأساس {v}%', 'Last model run': 'آخر تشغيل للنماذج', 'Users and roles': 'المستخدمون والأدوار', 'Add user': 'إضافة مستخدم',
  'Name': 'الاسم', 'Role': 'الدور', 'Last active': 'آخر نشاط', 'Active': 'نشط', 'Disabled': 'معطل', 'Pipeline checks': 'فحوصات النظام',
  'Passed': 'ناجح', 'Run time': 'مدة التشغيل', 'Failed': 'فشل', 'owner': 'المالك', 'manager': 'مدير', 'staff': 'موظف', 'admin': 'مسؤول النظام',
  // generic
  'Loading…': 'جاري التحميل…', 'Something went wrong.': 'حدث خطأ.', 'Try again': 'حاول مرة أخرى',
  'No analysis yet': 'لا يوجد تحليل بعد', 'Upload your sales data to get recommendations.': 'ارفع بيانات مبيعاتك للحصول على التوصيات.',
  'Go to Upload data': 'اذهب إلى رفع البيانات', 'Close': 'إغلاق', 'Cancel': 'إلغاء',
};

interface I18n { lang: Lang; setLang: (l: Lang) => void; t: (key: string, vars?: Record<string, string | number>) => string; dir: 'ltr' | 'rtl' }
const Ctx = createContext<I18n>({ lang: 'en', setLang: () => {}, t: (k) => k, dir: 'ltr' });
const KEY = 'decisionai.lang';

function initial(): Lang {
  try { return localStorage.getItem(KEY) === 'ar' ? 'ar' : 'en'; } catch { return 'en'; }
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initial);
  const dir = lang === 'ar' ? 'rtl' : 'ltr';
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = dir;
  }, [lang, dir]);
  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    try { localStorage.setItem(KEY, l); } catch { /* ignore */ }
  }, []);
  const t = useCallback((key: string, vars?: Record<string, string | number>) => {
    let s = lang === 'ar' ? AR[key] ?? key : key;
    if (vars) for (const [k, v] of Object.entries(vars)) s = s.replaceAll(`{${k}}`, String(v));
    return s;
  }, [lang]);
  const value = useMemo(() => ({ lang, setLang, t, dir: dir as 'ltr' | 'rtl' }), [lang, setLang, t, dir]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useI18n = () => useContext(Ctx);
