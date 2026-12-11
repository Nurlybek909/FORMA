const productPicker = byId('admin-products');
const variantPicker = byId('admin-variants');
const adminProductForm = byId('admin-product-form');
const variantForm = byId('admin-variant-form');
let adminProducts = [];

function selectedProduct() {
  return adminProducts.find(product => product.id === Number(productPicker.value));
}

function fillForm(form, record) {
  form.reset();
  if (!record) return;
  for (const input of form.elements) {
    if (!(input.name in record)) continue;
    if (input.type === 'checkbox') input.checked = record[input.name];
    else input.value = record[input.name];
  }
}

variantPicker.onchange = () => {
  fillForm(variantForm, selectedProduct()?.variants.find(variant => variant.id === Number(variantPicker.value)));
  showError(variantForm);
};
productPicker.onchange = () => {
  const product = selectedProduct();
  fillForm(adminProductForm, product);
  showError(adminProductForm);
  byId('admin-variant-section').hidden = !product;
  variantPicker.replaceChildren(new Option('Новый вариант', ''), ...(product?.variants ?? []).map(variant =>
    new Option(variant.size + ' / ' + variant.color + ' · ' + variant.stock + ' шт.', variant.id)));
  variantPicker.onchange();
};

async function refreshProducts(productId = '', variantId = '') {
  adminProducts = await api('/admin/products');
  productPicker.replaceChildren(new Option('Новый товар', ''), ...adminProducts.map(product =>
    new Option(product.name + (product.active ? '' : ' (скрыт)'), product.id)));
  productPicker.value = productId;
  productPicker.onchange();
  variantPicker.value = variantId;
  variantPicker.onchange();
}

adminProductForm.onsubmit = async event => {
  event.preventDefault();
  const id = productPicker.value;
  const data = formValues(adminProductForm);
  data.category_id = Number(data.category_id);
  data.price = Number(data.price);
  data.active = adminProductForm.elements.active.checked;
  try {
    const product = await api('/admin/products' + (id ? '/' + id : ''), id ? 'PUT' : 'POST', data);
    await refreshProducts(product.id);
    toast('Товар сохранён');
  } catch (error) { showError(adminProductForm, error); }
};

variantForm.onsubmit = async event => {
  event.preventDefault();
  const productId = productPicker.value;
  const id = variantPicker.value;
  const data = formValues(variantForm);
  data.stock = Number(data.stock);
  try {
    const path = id ? '/admin/variants/' + id : '/admin/products/' + productId + '/variants';
    const variant = await api(path, id ? 'PUT' : 'POST', data);
    await refreshProducts(productId, variant.id);
    toast('Вариант сохранён');
  } catch (error) { showError(variantForm, error); }
};

async function refreshAdminOrders() {
  const orders = await api('/admin/orders');
  byId('admin-orders').replaceChildren(...(orders.length ? orders.map(order => {
    const card = orderCard(order);
    const label = element('label', 'Статус заказа');
    const select = element('select');
    for (const status of ['Новый', 'В обработке', 'Выполнен']) select.add(new Option(status, status));
    select.value = order.status;
    select.onchange = async () => {
      select.disabled = true;
      byId('admin-error').textContent = '';
      try {
        await api('/admin/orders/' + order.id, 'PATCH', {status: select.value});
        await refreshAdminOrders();
      } catch (error) {
        select.value = order.status;
        byId('admin-error').textContent = error.message;
      } finally { select.disabled = false; }
    };
    label.append(select);
    card.append(label);
    return card;
  }) : [element('p', 'Заказов пока нет.')]));
}

function showAdminError(error) { byId('admin-error').textContent = error.message; }
refreshProducts().catch(showAdminError);
refreshAdminOrders().catch(showAdminError);
