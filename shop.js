const money = value => new Intl.NumberFormat('ru-KZ').format(value) + ' ₸';
const byId = id => document.getElementById(id);

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

async function api(path, method = 'GET', body) {
  const response = await fetch('/api' + path, {
    method,
    headers: body ? {'Content-Type': 'application/json'} : {},
    body: body ? JSON.stringify(body) : undefined
  });
  if (response.status === 204) return;
  const data = await response.json();
  if (!response.ok) {
    const fields = {name: 'Имя', email: 'Почта', password: 'Пароль', phone: 'Телефон',
                    address: 'Адрес', price: 'Цена', quantity: 'Количество', stock: 'Остаток'};
    throw new Error(Array.isArray(data.detail)
      ? data.detail.map(item => (fields[item.loc.at(-1)] ?? item.loc.at(-1)) + ' — проверьте значение').join('. ')
      : data.detail);
  }
  return data;
}

function formValues(form) {
  return Object.fromEntries(new FormData(form));
}

function showError(container, error) {
  container.querySelector('.error').textContent = error ? error.message : '';
}

let toastTimer;
function toast(message) {
  const box = byId('toast');
  box.textContent = message;
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.hidden = true, 3500);
}

function openDialog(id) {
  document.querySelector('dialog[open]')?.close();
  const dialog = byId(id);
  showError(dialog);
  dialog.showModal();
}

document.querySelectorAll('[data-close]').forEach(button => {
  button.onclick = () => button.closest('dialog').close();
});
document.querySelectorAll('[data-open]').forEach(button => {
  button.onclick = () => {
    openDialog(button.dataset.open);
    if (button.dataset.open === 'cart') loadCart();
  };
});
document.querySelector('[data-action="logout"]')?.addEventListener('click', async () => {
  try { await api('/logout', 'POST'); location.href = '/'; }
  catch (error) { toast(error.message); }
});

let registering = false;
const accountForm = byId('account-form');
function accountMode(register) {
  registering = register;
  byId('register-name').hidden = !register;
  accountForm.elements.name.disabled = !register;
  accountForm.elements.name.required = register;
  accountForm.elements.password.minLength = register ? 8 : 1;
  accountForm.elements.password.autocomplete = register ? 'new-password' : 'current-password';
  byId('account-title').textContent = register ? 'Регистрация' : 'Войти';
  byId('account-submit').textContent = register ? 'Зарегистрироваться' : 'Войти';
  byId('account-toggle').textContent = register ? 'Уже есть аккаунт' : 'Создать аккаунт';
  showError(byId('account'));
}
byId('account-toggle').onclick = () => accountMode(!registering);
accountForm.onsubmit = async event => {
  event.preventDefault();
  const button = byId('account-submit');
  button.disabled = true;
  try {
    const {email, password, name} = formValues(accountForm);
    if (registering) {
      await api('/register', 'POST', {name, email, password});
      accountMode(false);
    }
    await api('/login', 'POST', {email, password});
    location.reload();
  } catch (error) { showError(byId('account'), error); }
  finally { button.disabled = false; }
};

const filters = byId('filters');
if (filters) {
  let latestSearch = 0;
  const productForm = byId('product-form');
  const variantSelect = productForm.elements.variant_id;
  function openProduct(product) {
    byId('product-title').textContent = product.name;
    byId('product-description').textContent = product.description + ' · ' + money(product.price);
    variantSelect.replaceChildren(...product.variants.map(variant => {
      const option = new Option(variant.size + ' / ' + variant.color + ' · ' + variant.stock + ' шт.', variant.id);
      option.disabled = variant.stock === 0;
      option.dataset.stock = variant.stock;
      return option;
    }));
    variantSelect.value = product.variants.find(variant => variant.stock > 0).id;
    variantSelect.onchange();
    openDialog('product');
  }
  variantSelect.onchange = () => {
    productForm.elements.quantity.max = Math.min(99, Number(variantSelect.selectedOptions[0].dataset.stock));
    productForm.elements.quantity.value = 1;
  };
  productForm.onsubmit = async event => {
    event.preventDefault();
    if (!signedIn) {
      openDialog('account');
      toast('Войдите, чтобы добавить товар в корзину');
      return;
    }
    const button = productForm.querySelector('button');
    button.disabled = true;
    try {
      const data = formValues(productForm);
      const cart = await api('/cart', 'POST', {variant_id: Number(data.variant_id), quantity: Number(data.quantity)});
      byId('product').close();
      renderCart(cart);
      toast('Товар добавлен в корзину');
    } catch (error) { showError(byId('product'), error); }
    finally { button.disabled = false; }
  };

  function productCard(product) {
    const card = element('article', undefined, 'card');
    const image = element('img');
    image.src = '/static/' + product.image;
    image.alt = product.name;
    const meta = element('div', undefined, 'card-meta');
    meta.append(element('span', product.category.name, 'eyebrow'), element('h3', product.name));
    const line = element('div', undefined, 'card-line');
    const available = product.variants.some(variant => variant.stock > 0);
    const button = element('button', available ? 'Выбрать ↗' : 'Нет в наличии', 'outline');
    button.disabled = !available;
    button.onclick = () => openProduct(product);
    line.append(element('strong', money(product.price)), button);
    meta.append(line);
    card.append(image, meta);
    return card;
  }

  async function loadProducts(initial = false) {
    const search = ++latestSearch;
    const query = new URLSearchParams(Object.entries(formValues(filters)).filter(([, value]) => value));
    byId('catalog-error').textContent = '';
    try {
      const products = await api('/products?' + query);
      if (search !== latestSearch) return;
      if (initial) {
        for (const field of ['size', 'color']) {
          const values = products.flatMap(product => product.variants.map(variant => variant[field]));
          for (const value of [...new Set(values)]) filters.elements[field].add(new Option(value, value));
        }
      }
      byId('result-count').textContent = 'Найдено ' + products.length;
      byId('products').replaceChildren(...(products.length ? products.map(productCard) :
        [element('p', 'По вашим фильтрам ничего не найдено.')]));
    } catch (error) {
      if (search === latestSearch) byId('catalog-error').textContent = error.message;
    }
  }
  filters.onsubmit = event => { event.preventDefault(); loadProducts(); };
  filters.onreset = () => setTimeout(loadProducts, 0);
  loadProducts(true);
}

function renderCart(cart) {
  const container = byId('cart-items');
  byId('cart-count').textContent = cart.items.reduce((count, item) => count + item.quantity, 0);
  byId('checkout').hidden = cart.items.length === 0;
  byId('cart-total').textContent = money(cart.total);
  if (!cart.items.length) {
    container.replaceChildren(element('p', 'Корзина пока пуста.'));
    return;
  }
  container.replaceChildren(...cart.items.map(item => {
    const row = element('div', undefined, 'cart-line');
    const details = element('div');
    details.append(element('strong', item.product.name),
      element('div', [item.variant.size, item.variant.color, money(item.product.price)].join(' · '), 'subtle'));
    const controls = element('div', undefined, 'cart-controls');
    const quantity = element('input');
    quantity.type = 'number';
    quantity.min = 1;
    quantity.max = Math.max(1, Math.min(99, item.variant.stock));
    quantity.value = item.quantity;
    quantity.setAttribute('aria-label', 'Количество — ' + item.product.name);
    const remove = element('button', 'Удалить', 'plain');
    async function change(method, data) {
      showError(byId('cart'));
      remove.disabled = quantity.disabled = true;
      try {
        const path = '/cart/' + item.id;
        const updatedCart = await api(path, method, data);
        renderCart(updatedCart ?? await api('/cart'));
      } catch (error) {
        quantity.value = item.quantity;
        showError(byId('cart'), error);
        remove.disabled = quantity.disabled = false;
      }
    }
    quantity.onchange = () => change('PATCH', {quantity: Number(quantity.value)});
    remove.onclick = () => change('DELETE');
    controls.append(quantity, remove);
    row.append(details, controls);
    return row;
  }));
}

async function loadCart() {
  if (!signedIn) {
    const button = element('button', 'Войти', 'dark');
    button.onclick = () => openDialog('account');
    byId('cart-items').replaceChildren(element('p', 'Войдите, чтобы пользоваться корзиной.'), button);
    return;
  }
  try { renderCart(await api('/cart')); }
  catch (error) { showError(byId('cart'), error); }
}
if (signedIn) loadCart();

const checkoutForm = byId('checkout');
checkoutForm.onsubmit = async event => {
  event.preventDefault();
  const button = checkoutForm.querySelector('button');
  button.disabled = true;
  try {
    const order = await api('/orders', 'POST', formValues(checkoutForm));
    checkoutForm.reset();
    renderCart({items: [], total: 0});
    byId('cart').close();
    toast('Заказ №' + order.id + ' оформлен');
    if (byId('order-history')) {
      loadOrders();
      location.hash = 'orders';
    }
  } catch (error) { showError(byId('cart'), error); }
  finally { button.disabled = false; }
};

function orderCard(order) {
  const card = element('article', undefined, 'order');
  const header = element('div', undefined, 'order-head');
  header.append(element('strong', 'Заказ №' + order.id), element('span', order.status, 'status'),
    element('strong', money(order.total)));
  const list = element('ul');
  for (const item of order.items) list.append(element('li', item.name + ' · ' + item.size + ' · ' + item.color + ' × ' + item.quantity));
  card.append(header, list, element('p', order.address + ' · ' + order.phone, 'subtle'));
  return card;
}

async function loadOrders() {
  const history = byId('order-history');
  try {
    const orders = await api('/orders');
    history.replaceChildren(...(orders.length ? orders.map(orderCard) : [element('p', 'Заказов пока нет.')]));
  } catch (error) { history.textContent = error.message; }
}
if (byId('order-history')) loadOrders();
