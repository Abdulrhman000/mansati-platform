/** مساحات C14 (02-component-specs). ما له شاشة يُربط في ``App.tsx`` (T-117)، والباقي أغلفة بتنقل فقط. */
export interface Area {
  path: string;
  title: string;
  component: string;
}

export const AREAS: Area[] = [
  { path: "/setup", title: "معالج الإعداد", component: "C29" },
  { path: "/organization", title: "الهيكل والرسم المؤسسي", component: "C2" },
  { path: "/frameworks", title: "الأطر", component: "C3" },
  { path: "/library", title: "مكتبة المراجع", component: "C3" },
  { path: "/evidence", title: "الأدلة والمؤشرات", component: "C4" },
  { path: "/gaps", title: "الفجوات والجاهزية", component: "C5" },
  { path: "/studio", title: "الاستوديو", component: "C22" },
  { path: "/approvals", title: "صندوق الاعتماد", component: "C30" },
  { path: "/zero-bureaucracy", title: "تصفير البيروقراطية", component: "C25" },
  { path: "/reports", title: "المسودات والتقارير", component: "C6/C27" },
  { path: "/premium-reports", title: "التقارير المميزة", component: "C27" },
  { path: "/cockpit", title: "غرفة القيادة", component: "C30" },
  { path: "/rnd", title: "البحث والتطوير", component: "C24" },
  { path: "/capabilities", title: "القدرات والباقات", component: "C15" },
  { path: "/audit", title: "سجل التدقيق", component: "C10" },
];
