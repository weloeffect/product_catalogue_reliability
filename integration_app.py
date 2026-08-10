"""Streamlit control panel for the integration simulator."""

from __future__ import annotations

import os

import requests
import streamlit as st

API_URL = os.getenv("INTEGRATION_UI_API_URL", "http://localhost:8000").rstrip("/")
RESTAURANT_KEY = os.getenv("RESTAURANT_API_KEY", "restaurant-demo-key")
MARKETPLACE_KEY = os.getenv("MARKETPLACE_API_KEY", "marketplace-demo-key")
PREFIX = f"{API_URL}/api/v1"

st.set_page_config(page_title="Restaurant–Marketplace Simulator", page_icon="🔌", layout="wide")
st.title("Restaurant–Marketplace Integration Simulator")
st.caption(f"API: {API_URL} · Interactive documentation: {API_URL}/docs")


def call(method: str, path: str, *, system: str, payload: dict | None = None):
    header = (
        {"X-Restaurant-API-Key": RESTAURANT_KEY}
        if system == "restaurant" else {"X-Marketplace-API-Key": MARKETPLACE_KEY}
    )
    try:
        response = requests.request(method, f"{PREFIX}{path}", headers=header, json=payload, timeout=6)
        body = response.json() if response.content else None
        if not response.ok:
            st.error(f"HTTP {response.status_code}: {body.get('detail', body) if isinstance(body, dict) else body}")
            return None
        return body
    except requests.RequestException as exc:
        st.error(f"API unavailable: {exc}")
        return None


product_tab, order_tab, history_tab = st.tabs(["Products", "Orders", "Exchange history"])

with product_tab:
    st.subheader("Create and synchronize a restaurant product")
    with st.form("create-product"):
        columns = st.columns(3)
        name = columns[0].text_input("Name", "Classic Burger")
        price = columns[1].number_input("Price", min_value=0.01, value=12.90, step=0.10)
        currency = columns[2].text_input("Currency", "EUR", max_chars=3)
        category = columns[0].text_input("Category", "Burgers")
        description = columns[1].text_input("Description", "Beef, lettuce and tomato")
        active = columns[2].checkbox("Active", True)
        if st.form_submit_button("Create and sync", type="primary"):
            created = call("POST", "/restaurant/products", system="restaurant", payload={
                "name": name, "description": description, "price": price,
                "currency": currency, "category": category, "active": active,
            })
            if created:
                st.success(f"Product {created['id']} synchronized")

    restaurant_products = call("GET", "/restaurant/products", system="restaurant") or []
    marketplace_products = call("GET", "/marketplace/products", system="marketplace") or []
    left, right = st.columns(2)
    left.markdown("#### Restaurant catalogue")
    left.dataframe(restaurant_products, use_container_width=True, hide_index=True)
    right.markdown("#### Marketplace catalogue")
    right.dataframe(marketplace_products, use_container_width=True, hide_index=True)
    if restaurant_products:
        selected_product = st.selectbox("Product to edit", restaurant_products, format_func=lambda p: p["name"])
        edit_columns = st.columns(4)
        new_price = edit_columns[0].number_input("New price", min_value=0.01, value=float(selected_product["price"]))
        if edit_columns[1].button("Update price"):
            if call("PATCH", f"/restaurant/products/{selected_product['id']}", system="restaurant", payload={"price": new_price}):
                st.rerun()
        action = "deactivate" if selected_product["active"] else "activate"
        if edit_columns[2].button(action.title()):
            if call("POST", f"/restaurant/products/{selected_product['id']}/{action}", system="restaurant"):
                st.rerun()

with order_tab:
    marketplace_products = call("GET", "/marketplace/products", system="marketplace") or []
    active_products = [product for product in marketplace_products if product["active"]]
    st.subheader("Simulate a marketplace order")
    if active_products:
        with st.form("simulate-order"):
            product = st.selectbox("Product", active_products, format_func=lambda p: f"{p['name']} ({p['price']} {p['currency']})")
            quantity = st.number_input("Quantity", min_value=1, max_value=100, value=1)
            customer = st.text_input("Customer", "Alex Martin")
            address = st.text_input("Delivery address", "10 Market Street, Paris")
            if st.form_submit_button("Send order to restaurant", type="primary"):
                order = call("POST", "/marketplace/orders/simulate", system="marketplace", payload={
                    "customer_name": customer, "delivery_address": address,
                    "items": [{"product_id": product["id"], "quantity": quantity}],
                })
                if order:
                    st.success(f"Order {order['id']} received by the restaurant")
    else:
        st.info("Create an active product before simulating an order.")

    orders = call("GET", "/restaurant/orders", system="restaurant") or []
    st.dataframe(orders, use_container_width=True, hide_index=True)
    if orders:
        selected_order = st.selectbox("Order to advance", orders, format_func=lambda o: f"{o['id']} · {o['status']}")
        flow = ["received", "accepted", "preparing", "ready", "picked_up", "delivered"]
        position = flow.index(selected_order["status"])
        if position < len(flow) - 1:
            next_status = flow[position + 1]
            if st.button(f"Move to {next_status}"):
                if call("PATCH", f"/restaurant/orders/{selected_order['id']}/status", system="restaurant", payload={"status": next_status}):
                    st.rerun()
        else:
            st.success("This order has been delivered.")
        history = call("GET", f"/restaurant/orders/{selected_order['id']}/history", system="restaurant") or []
        st.dataframe(history, use_container_width=True, hide_index=True)

with history_tab:
    exchanges = call("GET", "/exchanges?limit=200", system="restaurant") or []
    st.dataframe(exchanges, use_container_width=True, hide_index=True)
    if st.button("Refresh history"):
        st.rerun()
