import { createServer } from "node:http";
import { createHmac } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { Liquid } from "liquidjs";

const root = new URL("../theme/", import.meta.url);
const read = name => readFileSync(new URL(name, root), "utf8");
const data = name => JSON.parse(read(name));
const liquid = new Liquid({
  root: fileURLToPath(new URL("snippets/", root)),
  extname: ".liquid",
  lenientIf: true,
  jsTruthy: true,
});
const escape = value => String(value).replace(/[&"'<>]/g, match => ({"&":"&amp;",'"':"&quot;","'":"&#39;","<":"&lt;",">":"&gt;"}[match]));
const languages = [
  {iso_code:"en", endonym_name:"English"},
  {iso_code:"zh-CN", endonym_name:"简体中文"},
];
const chineseRoot = "/zh-cn";
const isChinesePath = path => path === chineseRoot || path.startsWith(chineseRoot + "/");
const withoutLanguage = path => isChinesePath(path) ? path.slice(chineseRoot.length) || "/" : path;
const inLanguage = (value, language) => language === "zh-CN" && /^\/(?!\/)/.test(value) && !value.includes("\\")
  ? chineseRoot + value : value;
const languageCopy = {
  en:data("locales/en.default.json"),
  "zh-CN":data("locales/zh-CN.json"),
};
const previewChinese = JSON.parse(readFileSync(new URL("../preview/content.zh-CN.json", import.meta.url), "utf8"));
const previewCopyFields = new Set(["title","heading","label","primary_label","secondary_label","eyebrow","text",
  "quote","content","message","description","excerpt_or_content","question","answer","caption","person","bio",
  "page_title","page_description"]);
liquid.registerFilter("t", function (key, ...args) {
  const lang = this.context.get(["request","locale","iso_code"]);
  const from = copy => key.split(".").reduce((value, part) => value?.[part], copy);
  const options = Object.fromEntries(args.filter(Array.isArray));
  return (from(languageCopy[lang]) ?? from(languageCopy.en) ?? key)
    .replace(/\{\{\s*(\w+)\s*\}\}/g, (match, name) => name in options ? options[name] : match);
});

function localizePreview(value, language) {
  if (language !== "zh-CN") return value;
  if (Array.isArray(value)) return value.map(entry => localizePreview(entry, language));
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(Object.entries(value).map(([key, item]) => {
    if (typeof item !== "string") return [key, localizePreview(item, language)];
    if (key === "root_url" && item === "/") return [key, chineseRoot];
    if (key === "url" || key === "link" || key.endsWith("_url")) {
      return [key, /^\/(assets|preview)\//.test(item) ? item : inLanguage(item, language)];
    }
    if (previewCopyFields.has(key) && Object.hasOwn(previewChinese,item)) return [key, previewChinese[item]];
    return [key,item];
  }));
}
liquid.registerFilter("asset_url", name => `/assets/${name}`);
liquid.registerFilter("stylesheet_tag", url => `<link rel="stylesheet" href="${escape(url)}">`);
liquid.registerFilter("preload_tag", (url, ...attrs) => {
  const options = Object.fromEntries(attrs.filter(Array.isArray));
  return `<link rel="preload" href="${escape(url)}" as="${escape(options.as)}" type="${escape(options.type)}" crossorigin="${escape(options.crossorigin)}">`;
});
liquid.registerFilter("image_url", image => image?.url ?? image);
liquid.registerFilter("image_tag", (url, ...attrs) => {
  const options = Object.fromEntries(attrs.filter(Array.isArray));
  const tags = ["class", "loading", "fetchpriority", "width"].filter(key => options[key])
    .map(key => `${key}="${escape(options[key])}"`);
  return `<img src="${escape(url)}" width="1600" height="900" alt="${escape(options.alt ?? "")}" ${tags.filter(tag => !tag.startsWith("width=")).join(" ")}>`;
});
liquid.registerFilter("money", cents => `$${(Number(cents) / 100).toFixed(2)}`);

const link = (title, url, links = []) => ({title, url, links});
const shopLinks = [link("All pieces", "/collections/all"), link("Jewelry", "/collections/all"), link("Accessories · Coming soon", "#")];
const aboutLinks = [link("About Orfate", "/pages/about"), link("How it works", "/pages/how-it-works"), link("Journal", "/blogs/journal")];
const helpLinks = [link("Frequently asked questions", "/pages/faq"), link("Store policy", "/pages/policy")];
const routes = {
  root_url: "/", all_products_collection_url: "/collections/all", search_url: "/search",
  predictive_search_url: "/search/suggest", cart_url: "/cart", cart_add_url: "/cart/add", account_url: "/account",
  storefront_login_url: "/customer_authentication/login?return_to=%2F",
};
const picture = {url:"/preview/hero.webp"};
const hasPicture = existsSync(new URL("../preview/hero.webp", import.meta.url));
const catalog = JSON.parse(readFileSync(new URL("../preview/catalog.json", import.meta.url), "utf8"));
const previewPhotos = new Set(["hero.webp", ...catalog.flatMap(item => item.image ? [item.image] : [])]);
const pieces = catalog.map(({title,handle,code,base,price,image}) => {
  const variants = [
    {id:base + 1, title:"Small", price, sku:`${code}-1`, available:true},
    {id:base + 2, title:"Large", price:price + 400, sku:`${code}-2`, available:false},
  ];
  const productImage = image ? {url:`/preview/${image}`} : hasPicture ? picture : null;
  return {title,handle,url:`/products/${handle}`,price,available:true,
    metafields:{orfate:{product_code:{value:code}}}, variants, selected_or_first_available_variant:variants[0],
    description:"<p>A sample listing for the theme preview.</p>",object_type:"product",
    ...(productImage ? {featured_image:productImage,images:[productImage]} : {})};
});
const story = {title:"Notes on stone",url:"/blogs/journal/notes-on-stone",published_at:"2026-01-10",
  excerpt_or_content:"A closer look at the surfaces, shapes and colors of natural stone.",object_type:"article",
  content:'<p style="color:red;font:200 4rem serif"><font color="red">Natural stone carries its own variation.</font></p><h2>Texture and light</h2><p>Light changes the way a polished surface reads.</p>',
  ...(hasPicture ? {image:picture} : {}), metafields:{orfate:{subtitle:{value:"Texture, light and quiet color"},elements:{value:["Earth","Metal"]}}}};
const faq = {title:"Frequently asked questions",url:"/pages/faq",object_type:"page",content:""};
const allPages = {
  "/pages/preview":{title:"Sample page",content:"<p>This page illustrates the general content template.</p>"},
  "/pages/reading":{handle:"reading",title:"Discover my elements",url:"/pages/reading"},
  "/pages/my-home":{handle:"my-home",title:"My account",url:"/pages/my-home"},
  "/pages/account-details":{title:"Account details",url:"/pages/account-details"},
  "/pages/verify":{title:"Verify a piece",url:"/pages/verify"},
  "/pages/wishlist":{title:"Favorites",url:"/pages/wishlist"},
  "/pages/checkout":{title:"Checkout",handle:"checkout",url:"/pages/checkout"},
  "/pages/orders":{title:"Orders",handle:"orders",url:"/pages/orders"},
  "/pages/aftersales":{title:"Returns and support",url:"/pages/aftersales"},
  "/pages/email-preferences":{title:"Email preferences",url:"/pages/email-preferences"},
  "/pages/my-pieces":{title:"My pieces",url:"/pages/my-pieces"},
  "/pages/order-lookup":{title:"Find an order",handle:"order-lookup",url:"/pages/order-lookup"},
  "/pages/payment-preview":{title:"Payment preview",url:"/pages/payment-preview"},
  "/pages/about":{title:"About Orfate",content:"<p>Orfate explores jewelry through the traditional language of the five elements.</p>"},
  "/pages/our-world":{title:"Our world",content:"<p>Explore the materials and ideas behind Orfate.</p>"},
  "/pages/how-it-works":{title:"How it works",content:"<p>Wood, fire, earth, metal and water provide a vocabulary for color and material.</p>"},
  "/pages/policy":{title:"Store policy",content:"<h2>Preview</h2><p>This page illustrates the policy template.</p>"},
  "/pages/faq":faq,
};
export const previewTemplates = {
  "/":"index", "/search":"search", "/collections/all":"collection",
  ...Object.fromEntries(pieces.map(item => [item.url,"product"])),
  "/blogs/journal":"blog", "/blogs/journal/notes-on-stone":"article", "/blogs/journal/gallery":"article.gallery",
  "/blogs/journal/interview":"article.interview", "/cart":"cart", "/pages/preview":"page", "/pages/about":"page.about",
  "/pages/our-world":"page.our-world", "/pages/how-it-works":"page.how-it-works", "/pages/policy":"page.policy", "/pages/faq":"page.faq",
  "/pages/account-details":"page.account-details",
  "/pages/my-home":"page",
  "/pages/verify":"page.verify",
  "/pages/wishlist":"page.wishlist",
  "/pages/checkout":"page",
  "/pages/orders":"page",
  "/pages/aftersales":"page.aftersales",
  "/pages/email-preferences":"page.email-preferences",
  "/pages/my-pieces":"page.my-pieces",
  "/pages/order-lookup":"page",
  "/pages/payment-preview":"page.payment-preview",
  "/pages/reading":"page",
};
const typeByTemplate = {index:"index","404":"404"};

function settingsFor(sectionType, settings, target) {
  if (sectionType === "header") return {...settings, shop_menu:{links:shopLinks}, about_menu:{links:aboutLinks}, help_menu:{links:helpLinks}, discover_url:"/pages/reading", my_home_url:"/pages/my-home", account_details_url:"/pages/account-details"};
  if (sectionType === "announcement") return {...settings, enabled:true, message:"Explore the Orfate collection", link:"/collections/all"};
  if (sectionType === "page-content" && target === "page.policy") return {...settings, effective_date:"January 10, 2026"};
  if (sectionType === "article" && target === "article.interview") return {...settings, person:"Studio notes", bio:"An illustrative conversation about working with natural materials."};
  return settings;
}

async function renderSections(config, context, templateName) {
  const result = [];
  for (const [position,id] of config.order.entries()) {
    const schema = config.sections[id];
    if (schema.disabled) continue;
    const blocks = (schema.block_order ?? []).map(key => ({id:key,...schema.blocks[key], shopify_attributes:""}));
    if (schema.type === "hero") {
      if (hasPicture && blocks[0]) blocks[0].settings = {...blocks[0].settings,image:picture};
      if (blocks.length === 1) blocks.push({id:"preview2",type:"slide",settings:{heading:"Notes on stone",text:"Explore texture, light and quiet color in the journal.",label:"Read the journal",link:story.url,...(hasPicture ? {image:picture} : {})}});
    }
    if (schema.type === "faq") blocks.push(
      {id:"shipping",type:"category",settings:{heading:"Shipping"}},
      {id:"question",type:"question",settings:{question:"Where can I find shipping information?",answer:"<p>See the store’s shipping policy for delivery information.</p>"}},
    );
    if (schema.type === "article" && templateName === "article.gallery" && hasPicture) {
      blocks.push({id:"gallery",type:"photo",settings:{image:picture,caption:"Editorial preview image"}});
    }
    if (schema.type === "article" && templateName === "article.interview") {
      blocks.push({id:"interview",type:"qa",settings:{question:"What guides the choice of material?",answer:"<p>Color, texture and the way the piece feels in the hand.</p>"}});
    }
    const text = read(`sections/${schema.type}.liquid`)
      .replace(/\{%\s*schema\s*%\}[\s\S]*?\{%\s*endschema\s*%\}/g, "")
      .replace(/\{%\s*form\s+'product'[^%]+%\}([\s\S]*?)\{%\s*endform\s*%\}/g,
        '<form action="{{ routes.cart_add_url }}" method="post" class="shopify-product-form">$1</form>')
      .replace(/\{%\s*form\s+'localization'[^%]+%\}([\s\S]*?)\{%\s*endform\s*%\}/g,
        '<form method="post" action="/localization" class="language-switch"><input type="hidden" name="return_to" value="{{ preview_return_to | escape }}">$1</form>')
      .replace(/\{%\s*(?:paginate\s+[^%]+|endpaginate)\s*%\}/g, "");
    const section = localizePreview({
      id,index:position + 1,settings:settingsFor(schema.type,schema.settings ?? {},templateName),blocks,
    }, context.request.locale.iso_code);
    result.push(await liquid.parseAndRender(text, {...context, section}, {globals:context}));
  }
  return result.join("\n");
}

const suggestions = (q, language) => [...pieces,story,faq].filter(item =>
  [item.title,localizePreview(item, language).title].some(title => title.toLowerCase().includes(q.toLowerCase())));
export async function renderPage(url) {
  const path = withoutLanguage(url.pathname);
  const language = languages[isChinesePath(url.pathname) ? 1 : 0];
  const name = previewTemplates[path] ?? "404";
  const q = url.searchParams.get("q") ?? "";
  const matches = suggestions(q, language.iso_code);
  const page = allPages[path] ?? {};
  const collection = {handle:"all",title:"All pieces",url:routes.all_products_collection_url,products:pieces};
  const context = localizePreview({
    routes, page, product:pieces.find(item => item.url === path), collection, collections:{all:collection},
    customer:process.env.ORFATE_PREVIEW_API_PORT && process.env.ORFATE_PREVIEW_SIGNING_SECRET && process.env.ORFATE_PREVIEW_GUEST !== "true" ? {id:10001} : null,
    article:story, blog:{title:"Journal",articles:[story]},
    shop:{name:"Orfate",customer_accounts_enabled:true,policies:[{url:"/pages/policy",title:"Store policy"}]},
    pages:{"how-it-works":{url:"/pages/how-it-works"},reading:allPages["/pages/reading"],faq,
      "my-home":allPages["/pages/my-home"],"account-details":allPages["/pages/account-details"],
      verify:allPages["/pages/verify"],wishlist:allPages["/pages/wishlist"],
      checkout:allPages["/pages/checkout"],orders:allPages["/pages/orders"],"order-lookup":allPages["/pages/order-lookup"],
      "my-pieces":allPages["/pages/my-pieces"],aftersales:allPages["/pages/aftersales"]},
    settings:{orfate_bag_enabled:process.env.ORFATE_PREVIEW_BAG_ENABLED === "true",
      orfate_checkout_enabled:process.env.ORFATE_PREVIEW_CHECKOUT_ENABLED === "true",
      orfate_orders_enabled:process.env.ORFATE_PREVIEW_ORDERS_ENABLED === "true",
      orfate_aftersales_enabled:process.env.ORFATE_PREVIEW_AFTERSALES_ENABLED === "true",
      orfate_element_email_enabled:process.env.ORFATE_PREVIEW_ELEMENT_EMAIL_ENABLED === "true",
      orfate_holdings_enabled:process.env.ORFATE_PREVIEW_HOLDINGS_ENABLED === "true"},
    request:{locale:language,page_type:typeByTemplate[name] ?? name.split(".")[0]},
    localization:{language,available_languages:languages},
    preview_return_to:url.pathname + (path === "/pages/verify" ? "" : url.search),
    template:{suffix:name.split(".")[1]}, search:{performed:url.searchParams.has("q"),terms:q,results:matches,results_count:matches.length},
    cart:{item_count:0,items:[]}, canonical_url:name === "page.verify" ? url.origin + url.pathname : url.href,
    page_title:page.title ?? (name === "index" ? "Orfate" : name.split(".")[0]),
    page_description:"Local storefront theme preview", content_for_header:"",
  }, language.iso_code);
  context.content_for_layout = await renderSections(data(`templates/${name}.json`), context, name);
  const layout = read("layout/theme.liquid").replace(/\{% sections '([a-z-]+)' %\}/g, (_, group) => `{{ ${group.replaceAll("-","_")} }}`);
  for (const group of ["header-group","footer-group"]) context[group.replaceAll("-","_")] = await renderSections(data(`sections/${group}.json`), context, name);
  return {status:name === "404" ? 404 : 200,html:await liquid.parseAndRender(layout, context, {globals:context})};
}

async function previewProxy(req, res, url) {
  const port = Number(process.env.ORFATE_PREVIEW_API_PORT);
  const secret = process.env.ORFATE_PREVIEW_SIGNING_SECRET;
  res.setHeader("content-type", "application/json");
  if (!secret || !Number.isInteger(port) || port < 1 || port > 65535) {
    res.statusCode = 503;
    res.end(JSON.stringify({error:{code:"service_paused"}}));
    return;
  }
  if (!["GET", "PATCH", "POST", "PUT", "DELETE"].includes(req.method)) {
    res.statusCode = 405;
    res.end();
    return;
  }
  const fields = new URLSearchParams({
    logged_in_customer_id:process.env.ORFATE_PREVIEW_GUEST === "true" ? "" : "10001",
    path_prefix:"/apps/orfate", shop:"orfate-preview.myshopify.com",
    timestamp:String(Math.floor(Date.now() / 1000)),
  });
  const allowed = new Set([
    "q", "country", "parent", "after", "generation", "mode", "profile_id", "reading_id", "period",
    "sort", "category", "categories", "materials", "series", "attributes", "price_min", "price_max",
    "in_stock", "on_sale", "from_unmatched", "ticket", "product_code", "order", "quote_id", "page", "before",
  ]);
  for (const [name, value] of url.searchParams) {
    if (allowed.has(name)) fields.append(name, value);
  }
  fields.sort();
  const message = [...new Set(fields.keys())].map(key => `${key}=${fields.getAll(key).join(",")}`).join("");
  fields.set("signature", createHmac("sha256", secret).update(message).digest("hex"));
  const headers = {Accept:"application/json"};
  const key = req.headers["idempotency-key"];
  if (typeof key === "string") headers["Idempotency-Key"] = key;
  const guestCode = req.headers["x-orfate-guest-code"];
  if (typeof guestCode === "string") headers["X-Orfate-Guest-Code"] = guestCode;
  const cartToken = req.headers["x-orfate-cart-token"];
  if (typeof cartToken === "string") headers["X-Orfate-Cart-Token"] = cartToken;
  if (typeof req.headers.range === "string") headers.Range = req.headers.range;
  const options = {method:req.method, headers, redirect:"error"};
  if (req.method !== "GET") {
    headers["Content-Type"] = "application/json";
    options.body = req;
    options.duplex = "half";
  }
  try {
    const path = url.pathname.slice("/apps/orfate".length);
    const reply = await fetch(`http://127.0.0.1:${port}/proxy${path}?${fields}`, options);
    res.statusCode = reply.status;
    res.setHeader("cache-control", "no-store");
    res.setHeader("content-type",reply.headers.get("content-type") ?? "application/json");
    for (const name of ["accept-ranges", "content-range", "referrer-policy", "x-content-type-options"]) {
      const value = reply.headers.get(name);
      if (value) res.setHeader(name, value);
    }
    res.end(Buffer.from(await reply.arrayBuffer()));
  } catch {
    res.statusCode = 503;
    res.end(JSON.stringify({error:{code:"service_paused"}}));
  }
}

export function startPreview(port = Number(process.env.PORT ?? 4178)) {
  return createServer(async (req,res) => {
    const url = new URL(req.url ?? "/", `http://127.0.0.1:${port}`);
    try {
      if (req.method === "POST" && url.pathname === "/localization") {
        let body = "";
        for await (const chunk of req) {
          body += chunk;
          if (body.length > 8192) {res.writeHead(413).end();return;}
        }
        const form = new URLSearchParams(body);
        const language = languages.find(entry => entry.iso_code === form.get("language_code"));
        const destination = form.get("return_to") ?? "/";
        const target = new URL(destination, url.origin);
        if (!language || !destination.startsWith("/") || target.origin !== url.origin ||
            target.username || target.password || target.pathname.startsWith("//")) {
          res.writeHead(400).end();return;
        }
        const path = withoutLanguage(target.pathname);
        if (path.startsWith("//")) {res.writeHead(400).end();return;}
        res.writeHead(303,{Location:inLanguage(path, language.iso_code) + target.search + target.hash}).end();
        return;
      }
      const localProxy = /^\/apps\/orfate\/v1\/(?:me|places|reading-relationships|readings(?:\/[A-Za-z0-9-]+(?:\/text)?)?|listing(?:\/people)?|products\/(?:cards|context|[A-Za-z0-9_-]+\/(?:context|favorite|waitlist)))$/;
      const profileProxy = /^\/apps\/orfate\/v1\/(?:preferences(?:\/email-link)?|profiles(?:\/[A-Za-z0-9_-]+(?:\/(?:[A-Za-z0-9_-]+|addresses\/[a-z0-9-]+(?:\/default)?))?)?)$/;
      const verificationProxy = /^\/apps\/orfate\/v1\/verify(?:\/photo)?$/;
      const bagProxy = /^\/apps\/orfate\/v1\/(?:cart(?:\/session)?|wishlist(?:\/status)?|checkout(?:\/(?:quote|addresses|payment|preview))?)$/;
      const orderProxy = /^\/apps\/orfate\/v1\/orders(?:\/(?:lookup|OF-[A-F0-9]{32}(?:\/(?:cancel|holding|photos\/[0-9]+|items\/[0-9]+\/(?:card|holding)))?))?$/;
      const holdingsProxy = /^\/apps\/orfate\/v1\/holdings(?:\/(?:home|claim|gifts(?:\/[0-9]+)?|[0-9]+(?:\/photos\/[0-9]+)?))?$/;
      const aftersalesProxy = /^\/apps\/orfate\/v1\/aftersales(?:\/(?:evidence|AS-[A-F0-9]{32}))?$/;
      if (localProxy.test(url.pathname) || profileProxy.test(url.pathname) || verificationProxy.test(url.pathname) || bagProxy.test(url.pathname) || orderProxy.test(url.pathname) || holdingsProxy.test(url.pathname) || aftersalesProxy.test(url.pathname)) {
        await previewProxy(req, res, url);
        return;
      }
      if (withoutLanguage(url.pathname) === "/search/suggest.json") {
        const language = isChinesePath(url.pathname) ? "zh-CN" : "en";
        const entries = localizePreview(suggestions(url.searchParams.get("q") ?? "", language), language);
        res.setHeader("content-type","application/json; charset=utf-8");
        res.end(JSON.stringify({resources:{results:{
          products:entries.filter(item => item.object_type === "product"),
          articles:entries.filter(item => item.object_type === "article"),
          pages:entries.filter(item => item.object_type === "page"),
        }}}));
        return;
      }
      if (url.pathname === "/apps/orfate/v1/ping") {
        res.setHeader("content-type","application/json");
        res.end(JSON.stringify({status:"ok"}));
        return;
      }
      const asset = /^\/assets\/([a-zA-Z0-9_.-]+\.(?:js|css|woff2))$/.exec(url.pathname)?.[1];
      const photo = /^\/preview\/([a-z0-9-]+\.webp)$/.exec(url.pathname)?.[1];
      if (asset || photo && previewPhotos.has(photo)) {
        const location = asset ? new URL(`assets/${asset}`,root) : new URL(`../preview/${photo}`,import.meta.url);
        if (!existsSync(location)) {res.statusCode = 404;res.end();return;}
        const types = {css:"text/css",js:"text/javascript",woff2:"font/woff2",webp:"image/webp"};
        res.setHeader("content-type",types[url.pathname.split(".").at(-1)]);
        res.end(readFileSync(location));
        return;
      }
      const {status,html} = await renderPage(url);
      res.statusCode = status;
      res.setHeader("content-type","text/html; charset=utf-8");
      res.end(html);
    } catch (error) {
      console.error(error);
      res.statusCode = 500;
      res.end("Preview rendering failed.");
    }
  }).listen(port,"127.0.0.1",() => console.log(`Local preview http://127.0.0.1:${port}/`));
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) startPreview();
