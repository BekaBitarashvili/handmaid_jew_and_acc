/*
 * Alpine components for the storefront. Loaded (deferred) before Alpine itself,
 * so these are registered on `alpine:init`.
 *
 * Alpine runs as its CSP build (no `new Function`, SPEC §12): attribute expressions are
 * single expressions over component data (no statements, arrow functions or globals such
 * as `window`). Anything more goes into a method here.
 */
const PHONE = window.matchMedia("(max-width: 47.999rem)");
const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)");
const MOUSE = window.matchMedia("(hover: hover) and (pointer: fine)");
// Header shows the links from here; Georgian labels are wider (the `desk:` variant in main.css).
const DESKTOP_NAV = window.matchMedia(
  document.documentElement.lang === "ka" ? "(min-width: 80rem)" : "(min-width: 64rem)",
);

function isShown(el) {
  return el.isConnected && (el.checkVisibility ? el.checkVisibility() : el.offsetParent !== null);
}

function lockPageScroll(locked) {
  document.documentElement.classList.toggle("overflow-hidden", locked);
}

// Cart links open the drawer instead of the cart page, unless a modifier key asks for a
// new tab or window.
function openCartDrawer(event) {
  if (event.metaKey || event.ctrlKey || event.shiftKey) return;
  event.preventDefault();
  window.dispatchEvent(new CustomEvent("cart-load"));
}

document.addEventListener("alpine:init", () => {
  // Shop filters: a drawer (right side on desktop, full sheet on phones).
  Alpine.data("filterSheet", () => ({
    open: false,
    lockScroll(open) {
      lockPageScroll(open);
    },
  }));

  // Product gallery: one scroll-snap track for phone swipe and desktop thumbnails,
  // plus a fullscreen <dialog> viewer.
  Alpine.data("gallery", (count) => ({
    count,
    index: 0,
    zoomIndex: 0,
    zoomed: false,

    init() {
      window.addEventListener("gallery:show", (event) => this.go(event.detail));
    },
    clamp(i) {
      return Math.max(0, Math.min(this.count - 1, i));
    },
    scrollTrack(track, i, smooth = true) {
      track.scrollTo({
        left: i * track.clientWidth,
        behavior: smooth && !REDUCED_MOTION.matches ? "smooth" : "auto",
      });
    },
    sync() {
      const track = this.$refs.track;
      this.index = this.clamp(Math.round(track.scrollLeft / track.clientWidth));
    },
    go(i) {
      this.index = this.clamp(i);
      this.scrollTrack(this.$refs.track, this.index);
    },

    openZoom(i) {
      this.zoomIndex = this.clamp(i);
      this.$refs.dialog.showModal();
      lockPageScroll(true);
      this.$nextTick(() => this.scrollTrack(this.$refs.zoomTrack, this.zoomIndex, false));
    },
    closeZoom() {
      this.$refs.dialog.close();
    },
    onClose() {
      lockPageScroll(false);
      this.zoomed = false;
      this.go(this.zoomIndex); // land on the photo that was last viewed
    },
    zoomSync() {
      const track = this.$refs.zoomTrack;
      const i = this.clamp(Math.round(track.scrollLeft / track.clientWidth));
      if (i !== this.zoomIndex) this.zoomed = false;
      this.zoomIndex = i;
    },
    zoomGo(i) {
      this.zoomed = false;
      this.zoomIndex = this.clamp(i);
      this.scrollTrack(this.$refs.zoomTrack, this.zoomIndex);
    },
    // Mouse: click to magnify 2x around the pointer. Touch screens pinch-zoom natively.
    toggleZoom(event) {
      if (!MOUSE.matches) return;
      this.zoomed = !this.zoomed;
      this.moveZoom(event);
    },
    moveZoom(event) {
      if (!this.zoomed) return;
      const img = event.currentTarget;
      const box = img.getBoundingClientRect();
      const x = ((event.clientX - box.left) / box.width) * 100;
      const y = ((event.clientY - box.top) / box.height) * 100;
      img.style.transformOrigin = `${x}% ${y}%`;
    },
  }));

  // Variant pills: price, availability and photo follow the choice, without a request.
  Alpine.data("variantPicker", (dataId) => ({
    variants: [],
    selected: null,
    inCart: false, // one-of-a-kind piece already in the cart: "In your cart" instead of "Add"
    unique: false,

    init() {
      this.inCart = this.$el.dataset.inCart === "true";
      this.unique = this.$el.dataset.unique === "true";
      const source = document.getElementById(dataId);
      this.variants = source ? JSON.parse(source.textContent) : [];
      const first = this.variants.find((v) => v.available) || this.variants[0];
      this.selected = first ? first.id : null;
    },
    get current() {
      return this.variants.length > 1 ? this.variants.find((v) => v.id === this.selected) : null;
    },
    cartAdded(event) {
      if (this.unique && event.detail.variant === this.selected) this.inCart = true;
    },
    openCart(event) {
      openCartDrawer(event);
    },
    choose(id) {
      const variant = this.variants.find((v) => v.id === id);
      if (variant && variant.image !== null) {
        window.dispatchEvent(new CustomEvent("gallery:show", { detail: variant.image }));
      }
    },
  }));

  // Mobile menu (SPEC §9.5): full-screen overlay under the header bar. Scroll lock,
  // focus trap (✕ + menu links), page behind made inert, Esc / ✕ / link click close it,
  // focus returns to the burger.
  Alpine.data("mobileMenu", () => ({
    open: false,
    revealed: false, // set one frame after showing, so the staggered fade-in runs
    searchOpen: false,

    init() {
      DESKTOP_NAV.addEventListener("change", (event) => {
        if (event.matches) this.close(false); // rotated / resized to desktop width
      });
    },
    escape() {
      this.close();
      if (this.searchOpen) this.closeSearch();
    },
    openCart(event) {
      openCartDrawer(event);
    },
    openSearch() {
      if (this.open) this.close(false);
      this.searchOpen = true;
      this.$nextTick(() => this.$refs.searchInput.focus());
    },
    closeSearch() {
      this.searchOpen = false;
      this.$refs.searchButton.focus();
    },
    toggle() {
      this.open ? this.close() : this.show();
    },
    show() {
      this.searchOpen = false;
      this.open = true;
      this.$refs.menu.scrollTop = 0; // always open at the top (landscape menus scroll)
      lockPageScroll(true);
      this.setInert(true);
      requestAnimationFrame(() => requestAnimationFrame(() => (this.revealed = true)));
      this.$nextTick(() => this.$refs.menu.querySelector("a[href], button")?.focus());
    },
    close(returnFocus = true) {
      if (!this.open) return;
      this.open = false;
      this.revealed = false;
      lockPageScroll(false);
      this.setInert(false);
      if (returnFocus) this.$refs.toggle.focus();
    },
    setInert(value) {
      document.querySelectorAll("[data-inert-with-menu]").forEach((el) => (el.inert = value));
    },
    trap(event) {
      // Tab cycles through the ✕ and the menu only; every press is handled explicitly,
      // otherwise focus would continue to the next header element (the wordmark).
      if (!this.open) return;
      const focusable = [
        this.$refs.toggle,
        ...this.$refs.menu.querySelectorAll("a[href], button:not([disabled])"),
      ].filter((el) => el === this.$refs.toggle || el.offsetParent !== null);
      event.preventDefault();
      const current = focusable.indexOf(document.activeElement);
      const step = event.shiftKey ? -1 : 1;
      const next = current === -1 ? 0 : (current + step + focusable.length) % focusable.length;
      focusable[next].focus();
    },
  }));

  // Cart drawer (SPEC §9.5): a modal <dialog> — focus trap, Esc and inert page for free.
  // `show(true)` fetches the content first (header icon); after "Add to cart" the response
  // has already filled it, so `show(false)` only opens it.
  Alpine.data("cartDrawer", () => ({
    opener: null,
    openerForm: null,
    requester: null, // element that sent the last HTMX request ("Add to cart" forms)

    init() {
      // hx-disabled-elt disables the clicked button during the request, which drops focus
      // to <body>; remember the sender so focus can return to it when the drawer closes.
      document.body.addEventListener("htmx:beforeRequest", (event) => {
        this.requester = event.detail.elt;
      });
    },
    show(load) {
      const dialog = this.$refs.dialog;
      if (load) {
        htmx.ajax("GET", this.$root.dataset.url, { target: "#cart-drawer-body", swap: "innerHTML" });
      }
      if (dialog.open) return;
      const active = document.activeElement;
      this.opener = active && active !== document.body ? active : this.requester;
      if (this.opener?.matches?.("form")) this.opener = this.opener.querySelector("button");
      this.openerForm = this.opener?.closest?.("form[id]")?.id || null;
      dialog.showModal();
      lockPageScroll(true);
    },
    close() {
      this.$refs.dialog.close();
    },
    onClose() {
      lockPageScroll(false);
      // Back to what opened it; a card button may have been replaced by its "in cart" state.
      let target = this.opener;
      if (!target?.isConnected && this.openerForm) {
        target = document.getElementById(this.openerForm)?.querySelector("button");
      }
      // A one-of-a-kind piece hides "Add to cart" once it is in the cart: focus the
      // "In your cart" link that took its place instead of losing focus to <body>.
      if (target && !isShown(target)) {
        const replacement = target.closest("[data-cart-actions]")?.querySelector("[data-cart-return]");
        if (replacement && isShown(replacement)) target = replacement;
      }
      target?.focus();
      this.opener = this.openerForm = null;
    },
    backdrop(event) {
      if (event.target === this.$refs.dialog) this.close(); // click outside the panel
    },
    refocus() {
      // After a swap inside the open drawer, keep focus in it (the clicked button is gone).
      const dialog = this.$refs.dialog;
      if (dialog.open && !dialog.contains(document.activeElement)) {
        dialog.querySelector("[autofocus], button, a[href]")?.focus();
      }
    },
  }));

  // Home hero: manual slider (SPEC §9.6: no autoplay). Swipe on touch (scroll-snap),
  // ‹ › buttons and arrow keys; wraps around at the ends.
  Alpine.data("heroSlider", (count) => ({
    count,
    index: 0,
    get label() {
      const pad = (n) => String(n).padStart(2, "0");
      return `${pad(this.index + 1)} / ${pad(this.count)}`;
    },
    sync() {
      const track = this.$refs.track;
      this.index = Math.max(0, Math.min(this.count - 1, Math.round(track.scrollLeft / track.clientWidth)));
    },
    go(i) {
      this.index = (i + this.count) % this.count;
      this.$refs.track.scrollTo({
        left: this.index * this.$refs.track.clientWidth,
        behavior: REDUCED_MOTION.matches ? "auto" : "smooth",
      });
    },
  }));

  // Checkout: the address fields follow the delivery choice; the Pay button is disabled
  // while the form is being sent (no double submit).
  Alpine.data("checkoutForm", (address, fixedCity) => ({
    sending: false,
    address,
    fixedCity,
    pickDelivery(input) {
      this.address = input.dataset.address === "1";
      this.fixedCity = input.dataset.fixedCity === "1";
    },
  }));

  // A <details> that starts open from desktop width (the checkout summary).
  Alpine.data("openOnDesktop", () => ({
    init() {
      this.$el.open = window.matchMedia("(min-width: 64rem)").matches;
    },
  }));

  // Wishlist share link: copy, then say so for a moment.
  Alpine.data("copyLink", () => ({
    copied: false,
    copy() {
      navigator.clipboard.writeText(this.$refs.url.value).then(() => {
        this.copied = true;
        setTimeout(() => (this.copied = false), 2500);
      });
    },
  }));
});
