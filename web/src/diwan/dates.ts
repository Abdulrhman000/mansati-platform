/** يوم بالعربية بالتقويم الميلادي وأرقام 0–9. */
const DAY = new Intl.DateTimeFormat("ar-u-ca-gregory-nu-latn", { weekday: "long", day: "numeric", month: "long" });

export const formatDay = (iso: string): string => DAY.format(new Date(iso));
