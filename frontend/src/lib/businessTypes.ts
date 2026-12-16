// Business types offered when a shop signs up: the owner first picks a field, then a specialisation in it.
// Grouped as in the Egyptian retail and e-commerce market.
// The English name is what is saved; the Arabic name is only shown when the app is in Arabic.

export type BusinessType = { en: string; ar: string };
export type BusinessGroup = { en: string; ar: string; items: BusinessType[] };

export const BUSINESS_GROUPS: BusinessGroup[] = [
  { en: 'Food and grocery', ar: 'أغذية وبقالة', items: [
    { en: 'Grocery', ar: 'بقالة' },
    { en: 'Supermarket or mini-market', ar: 'سوبر ماركت أو ميني ماركت' },
    { en: 'Butcher and poultry', ar: 'جزارة ودواجن' },
    { en: 'Bakery', ar: 'مخبز' },
    { en: 'Fruit and vegetables', ar: 'فاكهة وخضروات' },
    { en: 'Nuts, coffee and spices', ar: 'مكسرات وبن وتوابل' },
    { en: 'Sweets and pastries', ar: 'حلويات' },
    { en: 'Dairy and cheese', ar: 'ألبان وجبن' },
    { en: 'Kiosk', ar: 'كشك' },
  ] },
  { en: 'Fashion', ar: 'ملابس وموضة', items: [
    { en: 'Clothing', ar: 'ملابس' },
    { en: "Children's wear", ar: 'ملابس أطفال' },
    { en: 'Shoes and bags', ar: 'أحذية وشنط' },
    { en: 'Underwear and lingerie', ar: 'ملابس داخلية' },
    { en: 'Sportswear', ar: 'ملابس رياضية' },
    { en: 'Veils and abayas', ar: 'طرح وعبايات' },
    { en: 'Fabrics and textiles', ar: 'أقمشة ومنسوجات' },
  ] },
  { en: 'Electronics', ar: 'إلكترونيات', items: [
    { en: 'General electronics', ar: 'إلكترونيات عامة' },
    { en: 'Mobiles and accessories', ar: 'موبايلات وإكسسوارات' },
    { en: 'Computers and laptops', ar: 'كمبيوتر ولابتوب' },
    { en: 'Home appliances', ar: 'أجهزة منزلية' },
    { en: 'Electrical supplies', ar: 'أدوات كهربائية' },
  ] },
  { en: 'Home', ar: 'المنزل', items: [
    { en: 'Home and kitchen', ar: 'أدوات منزلية ومطبخ' },
    { en: 'Furniture', ar: 'أثاث' },
    { en: 'Home decor', ar: 'ديكور منزلي' },
    { en: 'Bedding and carpets', ar: 'مفروشات وسجاد' },
    { en: 'Lighting', ar: 'إضاءة' },
  ] },
  { en: 'Health and beauty', ar: 'صحة وتجميل', items: [
    { en: 'Pharmacy', ar: 'صيدلية' },
    { en: 'Cosmetics and perfumes', ar: 'مستحضرات تجميل وعطور' },
    { en: 'Optical shop', ar: 'نظارات' },
    { en: 'Medical supplies', ar: 'مستلزمات طبية' },
  ] },
  { en: 'Gifts and personal items', ar: 'هدايا ومستلزمات شخصية', items: [
    { en: 'Gold and jewellery', ar: 'ذهب ومجوهرات' },
    { en: 'Watches and accessories', ar: 'ساعات وإكسسوارات' },
    { en: 'Gifts', ar: 'هدايا' },
    { en: 'Toys', ar: 'لعب أطفال' },
    { en: 'Flowers', ar: 'ورد' },
  ] },
  { en: 'Books, sports and pets', ar: 'كتب ورياضة وحيوانات أليفة', items: [
    { en: 'Books and stationery', ar: 'كتب وأدوات مكتبية' },
    { en: 'Sports equipment', ar: 'أدوات رياضية' },
    { en: 'Pet shop', ar: 'مستلزمات حيوانات أليفة' },
    { en: 'Tobacco', ar: 'دخان ومعسل' },
  ] },
  { en: 'Hardware and building', ar: 'عدد ومواد بناء', items: [
    { en: 'Building materials', ar: 'مواد بناء' },
    { en: 'Paint', ar: 'دهانات' },
    { en: 'Tools and hardware', ar: 'عدد وأدوات' },
    { en: 'Sanitary ware', ar: 'أدوات صحية' },
  ] },
  { en: 'Cars', ar: 'سيارات', items: [
    { en: 'Car spare parts', ar: 'قطع غيار سيارات' },
    { en: 'Tyres and oils', ar: 'كاوتش وزيوت' },
  ] },
  { en: 'Online selling', ar: 'البيع أونلاين', items: [
    { en: 'Online store', ar: 'متجر إلكتروني' },
    { en: 'Marketplace seller (Amazon, Noon, Jumia)', ar: 'بائع على المنصات (أمازون، نون، جوميا)' },
    { en: 'Social media seller (Facebook, Instagram, TikTok, WhatsApp)', ar: 'بائع على السوشيال ميديا (فيسبوك، إنستجرام، تيك توك، واتساب)' },
    { en: 'Home-based business', ar: 'مشروع منزلي' },
  ] },
  { en: 'Wholesale and distribution', ar: 'جملة وتوزيع', items: [
    { en: 'Wholesale', ar: 'تجارة جملة' },
    { en: 'Distributor', ar: 'موزع' },
  ] },
  { en: 'Services, food service and making', ar: 'خدمات ومطاعم وتصنيع', items: [
    { en: 'Restaurant or cafe', ar: 'مطعم أو كافيه' },
    { en: 'Beauty salon', ar: 'صالون تجميل' },
    { en: 'Repair shop', ar: 'ورشة صيانة' },
    { en: 'Small factory', ar: 'مصنع صغير' },
    { en: 'Handicrafts', ar: 'حرف يدوية' },
    { en: 'Farm and agriculture', ar: 'مزرعة وزراعة' },
  ] },
  { en: 'Other', ar: 'أخرى', items: [
    { en: 'Other', ar: 'أخرى' },
  ] },
];

export const DEFAULT_BUSINESS_TYPE = 'Home and kitchen';

/** The field (group) that a saved business type belongs to; the first field when it is not in the list. */
export function groupOf(type: string): BusinessGroup {
  return BUSINESS_GROUPS.find((g) => g.items.some((x) => x.en === type)) ?? BUSINESS_GROUPS[0];
}
