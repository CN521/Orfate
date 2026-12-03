import {pageLocale, storePath} from "../language";

type Payment = {order_no:string; payment_url:string | null; payment_host?:string};

export function paymentLink(payment: Payment): URL | null {
  if (!payment.payment_url) return null;
  try {
    const url = new URL(payment.payment_url,location.origin);
    if (url.username || url.password || url.hash) return null;
    if (payment.payment_host) {
      if (!payment.payment_url.startsWith("https://") || url.protocol !== "https:" ||
          url.port || url.hostname !== payment.payment_host) return null;
      const locale = pageLocale().toLowerCase();
      if (locale === "zh-cn") url.searchParams.set("locale", "zh-CN");
      if (locale === "en" || locale.startsWith("en-")) url.searchParams.set("locale", "en");
      return url;
    }
    if (url.origin !== location.origin || url.pathname !== "/pages/payment-preview" ||
        url.searchParams.get("order") !== payment.order_no) return null;
    url.pathname = storePath("/pages/payment-preview");
    return url;
  } catch {return null;}
}
