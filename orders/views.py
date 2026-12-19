import json
import re
from decimal import Decimal, InvalidOperation
from functools import wraps
import secrets
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.db.models import F, Sum, Q, Count, DecimalField, ExpressionWrapper
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.utils.text import slugify
from .models import (
    Branch,
    BranchGarment,
    BranchPriceOverride,
    CompanyAccessSettings,
    Expense,
    GarmentItem,
    Order,
    OrderItem,
)


# =========================================================
# CONFIGURATION
# =========================================================

SETTINGS_PASSWORD_HASH = make_password("SOFTCEO2026")

PRICE_FIELDS = [
    "washing_price",
    "ironing_price",
    "wash_iron_price",
    "starching_price",
    "starching_iron_price",
    "starching_wash_price",
]

SERVICE_PRICE_FIELDS = {
    "WASHING": "washing_price",
    "IRONING": "ironing_price",
    "WASH_IRON": "wash_iron_price",
    "STARCHING": "starching_price",
    "STARCHING_IRON": "starching_iron_price",
    "STARCHING_WASH": "starching_wash_price",
}

SERVICE_LABELS = {
    "washing": "WASHING",
    "ironing": "IRONING",
    "washing + ironing": "WASH_IRON",
    "wash + iron": "WASH_IRON",
    "starching": "STARCHING",
    "starching + ironing": "STARCHING_IRON",
    "starching + washing": "STARCHING_WASH",
    "wash_iron": "WASH_IRON",
    "washing_iron": "WASH_IRON",
    "starching_iron": "STARCHING_IRON",
    "starching_wash": "STARCHING_WASH",
    "starch + iron": "STARCHING_IRON",
    "starch + wash": "STARCHING_WASH",
}


RAW_GARMENT_PRICES = [
    ["T-shirt", 200, 200, 350, 550, 400, 400],
    ["Polo", 200, 200, 350, 550, 400, 400],
    ["Shirt", 200, 200, 350, 550, 400, 400],
    ["Trouser", 200, 200, 350, 550, 400, 400],
    ["Jeans", 250, 200, 400, 600, 400, 450],
    ["Native top", 250, 200, 400, 600, 400, 450],
    ["Native trousers", 250, 200, 400, 600, 400, 450],
    ["Bedsheet", None, None, 500, None, None, None],
    ["Duvet small", 1500, None, None, None, None, 1700],
    ["Duvet large", 2000, None, None, None, None, 2200],
    ["Towel", 400, None, None, 600, None, 600],
    ["Pillow case", None, None, 100, None, None, None],
    ["Jalabia / Garment", None, None, 500, 700, None, None],
    ["Singlets", 200, 200, 200, 400, None, None],
    ["Shoes", 800, None, None, None, None, None],
    ["Suits", None, None, 2000, 2200, None, None],
    ["Cap", 250, None, None, 450, None, 450],
    ["Agbada full set", None, None, 1500, 1700, 1700, 1700],
    ["Hijab", None, None, 300, 500, None, None],
    ["Gown", None, None, 400, 600, None, None],
    ["Skirt", None, None, 300, 500, None, None],
    ["Ladies top", 300, 300, 300, 500, 500, 500],
    ["socks", None, None, 200, 400, None, None],
    ["Boxers", None, None, 200, 400, None, None],
    ["scarf", None, None, 200, 400, None, None],
    ["wrapper", None, None, 350, 550, None, None],
    ["Jean shorts", 200, 200, 350, 550, 400, 400],
    ["Shorts trousers", 200, 200, 350, 550, 400, 400],
    ["Prayer mat", 1500, 1500, 1500, 1700, 1700, 1700],
    ["Agbada", 350, 350, 700, 900, 550, 550],
    ["Jean jacket", 250, 200, 400, 600, 400, 450],
    ["Bed cover", None, None, 1500, 1700, None, None],
    ["Hoodie", 200, 200, 350, 550, 400, 400],
    ["Robe", None, None, 1000, 1200, None, None],
    ["Bag", None, None, 1000, 1200, None, None],
]


# =========================================================
# BRANCH SESSION AND ACCESS
# =========================================================

def get_current_branch(request):
    branch_id = request.session.get("soft_laundry_branch_id")

    if not branch_id:
        return None

    return Branch.objects.filter(
        pk=branch_id,
        is_active=True,
    ).first()

def is_master_admin(request):
    branch = get_current_branch(request)

    return bool(
        branch
        and request.session.get("soft_laundry_master_admin_branch_id")
        == branch.id
    )
def company_password_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        branch = get_current_branch(request)

        if not request.session.get("soft_laundry_authenticated") or not branch:
            request.session.flush()
            return redirect("orders:login")

        request.current_branch = branch
        return view_func(request, *args, **kwargs)

    return wrapper


def _get_staff_name(request):
    return "Soft Laundry Staff"


def _branch_context(request):
    branch = get_current_branch(request)
    return {
        "branch": branch,
        "branch_name": branch.name if branch else "",
        "staff_name": _get_staff_name(request),
        "staff_role": "Staff",
    }


# =========================================================
# LOGIN
# =========================================================

def login_view(request):
    error = ""

    if request.method == "POST":
        branch_code = request.POST.get("branch_code", "").strip()
        entered_password = request.POST.get("password", "")

        master_password = secrets.compare_digest(
            entered_password,
            settings.MASTER_ADMIN_PASSWORD,
        )

        # Dedicated Master Admin dashboard login.
        if branch_code.upper() == "SOFTMASTERADMIN" and master_password:
            request.session.flush()
            request.session["soft_laundry_master_admin_authenticated"] = True

            return redirect("orders:master_admin_dashboard")

        # Ordinary branch login or universal Master Admin password.
        branch = Branch.objects.filter(
            code__iexact=branch_code,
            is_active=True,
        ).first()

        if branch:
            normal_password = check_password(
                entered_password,
                branch.password_hash,
            )

            if master_password or normal_password:
                request.session.flush()
                request.session["soft_laundry_authenticated"] = True
                request.session["soft_laundry_branch_id"] = branch.pk

                if master_password:
                    request.session["soft_laundry_master_admin_branch_id"] = branch.pk

                return redirect("orders:home")

        error = "Incorrect branch details or password."

    return render(request, "login.html", {"error": error})
# =========================================================
# GENERAL HELPERS
# =========================================================

def _parse_decimal(raw_value, default=Decimal("0.00")):
    try:
        value = Decimal(str(raw_value or "").strip())
        if not value.is_finite():
            return default
        return max(Decimal("0.00"), value)
    except (InvalidOperation, AttributeError, TypeError, ValueError):
        return default


def _total_amount_expression(prefix=""):
    """Match the Order.total_amount calculation using database fields."""
    return ExpressionWrapper(
        F(f"{prefix}subtotal")
        + F(f"{prefix}express_fee")
        + F(f"{prefix}fulfillment_fee")
        - F(f"{prefix}discount"),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )


def _get_master_garment_catalog():
    for row in RAW_GARMENT_PRICES:
        GarmentItem.objects.get_or_create(
            name=row[0],
            defaults={
                "washing_price": row[1],
                "ironing_price": row[2],
                "wash_iron_price": row[3],
                "starching_price": row[4],
                "starching_iron_price": row[5],
                "starching_wash_price": row[6],
            },
        )

    return GarmentItem.objects.all().order_by("name")


def _effective_garment_prices(branch, garment):
    override = BranchPriceOverride.objects.filter(
        branch=branch,
        garment=garment,
    ).first()

    source = override if override else garment

    return {
        field: getattr(source, field)
        for field in PRICE_FIELDS
    }


def _get_garment_catalog(branch):
    catalog = []

    for garment in _get_master_garment_catalog():
        prices = _effective_garment_prices(branch, garment)

        catalog.append({
            "name": garment.name,
            "WASHING": float(prices["washing_price"]) if prices["washing_price"] is not None else None,
            "IRONING": float(prices["ironing_price"]) if prices["ironing_price"] is not None else None,
            "WASH_IRON": float(prices["wash_iron_price"]) if prices["wash_iron_price"] is not None else None,
            "STARCHING": float(prices["starching_price"]) if prices["starching_price"] is not None else None,
            "STARCHING_IRON": float(prices["starching_iron_price"]) if prices["starching_iron_price"] is not None else None,
            "STARCHING_WASH": float(prices["starching_wash_price"]) if prices["starching_wash_price"] is not None else None,
        })

    for garment in BranchGarment.objects.filter(
        branch=branch
    ).order_by("name"):
        catalog.append({
            "name": garment.name,
            "WASHING": float(garment.washing_price) if garment.washing_price is not None else None,
            "IRONING": float(garment.ironing_price) if garment.ironing_price is not None else None,
            "WASH_IRON": float(garment.wash_iron_price) if garment.wash_iron_price is not None else None,
            "STARCHING": float(garment.starching_price) if garment.starching_price is not None else None,
            "STARCHING_IRON": float(garment.starching_iron_price) if garment.starching_iron_price is not None else None,
            "STARCHING_WASH": float(garment.starching_wash_price) if garment.starching_wash_price is not None else None,
        })

    return catalog


def _get_edit_garment_catalog(branch):
    return {
        item["name"]: {
            service: item[service]
            for service in SERVICE_PRICE_FIELDS
            if item[service] is not None
        }
        for item in _get_garment_catalog(branch)
    }


def get_current_garment_price(garment_name, service_code, branch):
    field = SERVICE_PRICE_FIELDS.get(service_code)

    if not field:
        return None

    garment = GarmentItem.objects.filter(
        name__iexact=garment_name.strip()
    ).first()

    if garment:
        prices = _effective_garment_prices(branch, garment)
        return prices[field]

    custom = BranchGarment.objects.filter(
        branch=branch,
        name__iexact=garment_name.strip(),
    ).first()

    if custom:
        return getattr(custom, field)

    return None


def _parse_price_fields(post_data):
    values = {}

    for field in PRICE_FIELDS:
        raw = post_data.get(field, "").strip()

        if not raw:
            values[field] = None
            continue

        try:
            value = Decimal(raw)

            if not value.is_finite() or value < 0:
                raise InvalidOperation

            values[field] = value

        except (InvalidOperation, ValueError):
            raise ValueError("Enter valid non-negative prices.")

    return values


# =========================================================
# DASHBOARD
# =========================================================

@company_password_required
def home(request):
    branch = request.current_branch

    total_orders = Order.objects.filter(
        branch=branch
    ).count()

    outstanding_followups = (
        Order.objects.filter(branch=branch)
        .annotate(_calculated_total=_total_amount_expression())
        .filter(_calculated_total__gt=F("amount_paid"))
        .order_by("-created_at", "-pk")
    )

    return render(request, "index.html", {
        **_branch_context(request),
        "total_orders": total_orders,
        "outstanding_followups": outstanding_followups,
    })


# =========================================================
# PRICE LIST MANAGEMENT
# =========================================================

@company_password_required
def price_list_view(request):
    branch = request.current_branch
    unlocked = price_list_unlocked(request, branch)

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "unlock":
            password = request.POST.get("password", "")

            if check_password(password, SETTINGS_PASSWORD_HASH):
                request.session["soft_laundry_price_unlocked_branch_id"] = branch.pk
                messages.success(request, "Price editing unlocked.")
            else:
                messages.error(request, "Incorrect password.")

            return redirect("orders:price_list")

        if action == "lock":
            request.session.pop("soft_laundry_price_unlocked_branch_id", None)
            messages.success(request, "Price editing locked.")
            return redirect("orders:price_list")

        if not unlocked:
            messages.error(request, "Unlock price editing first.")
            return redirect("orders:price_list")

        if action == "add":
            name = request.POST.get("name", "").strip()

            if not name:
                messages.error(request, "Enter a garment name.")
                return redirect("orders:price_list")

            exists_master = GarmentItem.objects.filter(
                name__iexact=name
            ).exists()

            exists_custom = BranchGarment.objects.filter(
                branch=branch,
                name__iexact=name,
            ).exists()

            if exists_master or exists_custom:
                messages.error(request, "This garment already exists.")
                return redirect("orders:price_list")

            try:
                values = _parse_price_fields(request.POST)
                BranchGarment.objects.create(
                    branch=branch,
                    name=name,
                    **values,
                )
                messages.success(request, f"{name} added successfully.")
            except ValueError as exc:
                messages.error(request, str(exc))

            return redirect("orders:price_list")

        if action == "update":
            item_id = request.POST.get("item_id", "")

            try:
                values = _parse_price_fields(request.POST)

                if item_id.startswith("custom-"):
                    custom_id = item_id.replace("custom-", "", 1)

                    garment = get_object_or_404(
                        BranchGarment,
                        pk=custom_id,
                        branch=branch,
                    )

                    for field, value in values.items():
                        setattr(garment, field, value)

                    garment.save()

                else:
                    garment = get_object_or_404(
                        GarmentItem,
                        pk=item_id,
                    )

                    BranchPriceOverride.objects.update_or_create(
                        branch=branch,
                        garment=garment,
                        defaults=values,
                    )

                messages.success(request, "Garment prices updated.")

            except (ValueError, InvalidOperation):
                messages.error(request, "Please enter valid non-negative prices.")

            return redirect("orders:price_list")

    master_garments = _get_master_garment_catalog()
    garments = []

    for garment in master_garments:
        prices = _effective_garment_prices(branch, garment)

        garments.append({
            "id": garment.pk,
            "item_id": str(garment.pk),
            "name": garment.name,
            **prices,
        })

    for garment in BranchGarment.objects.filter(
        branch=branch
    ).order_by("name"):
        garments.append({
            "id": garment.pk,
            "item_id": f"custom-{garment.pk}",
            "name": garment.name,
            **{
                field: getattr(garment, field)
                for field in PRICE_FIELDS
            },
        })

    return render(request, "price_list.html", {
        **_branch_context(request),
        "garments": garments,
        "unlocked": unlocked,
    })


# =========================================================
# GARMENT PARSING
# =========================================================

def parse_garments(items_text, default_service, branch):
    result = []

    pattern = (
        r'(\d+)\s*[x×]\s*([^(,;\n|]+?)'
        r'\s*(?:\(([^()]*)\))?'
        r'(?=\s*[,;\n|]|$)'
    )

    for match in re.finditer(
        pattern,
        items_text or "",
        re.IGNORECASE,
    ):
        quantity = max(1, int(match.group(1)))
        name = match.group(2).strip()
        service_text = (match.group(3) or "").strip().lower()

        service = SERVICE_LABELS.get(
            service_text,
            default_service,
        )

        if service not in SERVICE_PRICE_FIELDS:
            continue

        price = get_current_garment_price(
            name,
            service,
            branch,
        )

        result.append({
            "garment_name": name,
            "service": service,
            "quantity": quantity,
            "unit_price": price,
            "line_total": price * quantity if price is not None else None,
        })

    return result


def _save_order_garments(order, garments):
    order.garments.all().delete()

    for garment in garments:
        if garment["unit_price"] is None:
            raise ValueError(
                f'No price is set for {garment["garment_name"]} '
                f'({garment["service"]}).'
            )

        OrderItem.objects.create(
            order=order,
            garment_name=garment["garment_name"],
            service=garment["service"],
            quantity=garment["quantity"],
            unit_price=garment["unit_price"],
            line_total=garment["line_total"],
        )


# =========================================================
# CUSTOMER SUGGESTIONS
# =========================================================

@company_password_required
def customer_suggestions_view(request):
    branch = request.current_branch
    query = (request.GET.get("q") or "").strip()

    if not query:
        return JsonResponse({"suggestions": []})

    recent_orders = Order.objects.filter(
        branch=branch,
    ).filter(
        models_q_customer(query)
    ).order_by("-created_at")[:30]

    seen = set()
    suggestions = []

    for order in recent_orders:
        key = (
            order.customer_name.strip().lower(),
            order.customer_phone.strip(),
        )

        if key in seen:
            continue

        seen.add(key)
        suggestions.append({
            "name": order.customer_name,
            "phone": order.customer_phone,
        })

        if len(suggestions) >= 8:
            break

    return JsonResponse({"suggestions": suggestions})


def models_q_customer(query):
    from django.db.models import Q
    return Q(customer_name__icontains=query) | Q(customer_phone__icontains=query)


# =========================================================
# CREATE ORDER
# =========================================================

@company_password_required
@transaction.atomic
def order_create_view(request):
    branch = request.current_branch
    errors = []

    form_data = {
        "customer_name": "",
        "customer_phone": "",
        "items_brought": "",
        "service_needed": Order.Service.WASH_IRON,
        "is_urgent": False,
        "express_fee": "0.00",
        "subtotal": "0.00",
        "discount": "0.00",
        "fulfillment_type": "SHOP",
        "fulfillment_fee": "0.00",
    }

    if request.method == "POST":
        customer_name = (request.POST.get("customer_name") or "").strip()
        customer_phone = (request.POST.get("customer_phone") or "").strip()
        items_brought = (request.POST.get("items_brought") or "").strip()

        service_needed = request.POST.get(
            "service_needed",
            Order.Service.WASH_IRON,
        )

        is_urgent = request.POST.get("is_urgent") == "on"
        express_fee = _parse_decimal(request.POST.get("express_fee"))
        discount = _parse_decimal(request.POST.get("discount"))

        fulfillment_type = request.POST.get("fulfillment_type") or "SHOP"
        fulfillment_fee = _parse_decimal(request.POST.get("fulfillment_fee"))

        valid_fulfillment_types = {
            "SHOP", "PICKUP", "DELIVERY", "PICKUP_DELIVERY"
        }

        if fulfillment_type not in valid_fulfillment_types:
            errors.append("Please select a valid pickup/delivery option.")

        if fulfillment_type == "SHOP":
            fulfillment_fee = Decimal("0.00")

        if not customer_name or not customer_phone or not items_brought:
            errors.append(
                "Customer name, phone number, and items brought are required."
            )

        if service_needed not in dict(Order.Service.choices):
            errors.append("Please select a valid service.")

        if is_urgent and express_fee <= 0:
            errors.append("Enter an express fee greater than 0.00 for urgent orders.")

        garments = parse_garments(
            items_brought,
            service_needed,
            branch,
        )

        if not garments:
            errors.append("No valid garments were found.")

        for garment in garments:
            if garment["unit_price"] is None:
                errors.append(
                    f'No price is set for {garment["garment_name"]} '
                    f'({garment["service"]}).'
                )

        subtotal = sum(
            (
                garment["line_total"]
                for garment in garments
                if garment["line_total"] is not None
            ),
            Decimal("0.00"),
        )

        if discount > subtotal + express_fee + fulfillment_fee:
            errors.append("Discount cannot exceed the order total.")

        form_data.update({
            "customer_name": customer_name,
            "customer_phone": customer_phone,
            "items_brought": items_brought,
            "service_needed": service_needed,
            "is_urgent": is_urgent,
            "express_fee": str(express_fee),
            "subtotal": str(subtotal),
            "discount": str(discount),
            "fulfillment_type": fulfillment_type,
            "fulfillment_fee": str(fulfillment_fee),
        })

        if not errors:
            order = Order.objects.create(
                branch=branch,
                customer_name=customer_name,
                customer_phone=customer_phone,
                items_brought=items_brought,
                service_needed=service_needed,
                is_urgent=is_urgent,
                express_fee=express_fee if is_urgent else Decimal("0.00"),
                subtotal=subtotal,
                discount=discount,
                fulfillment_type=fulfillment_type,
                fulfillment_fee=fulfillment_fee,
            )

            _save_order_garments(order, garments)

            if request.POST.get("action") == "save_and_print":
                return redirect(
                    "orders:order_receipt",
                    order_id=order.pk,
                )

            return redirect("orders:records")

    catalog = _get_garment_catalog(branch)

    return render(request, "new_order.html", {
        **_branch_context(request),
        "garment_catalog": catalog,
        "garment_catalog_json": json.dumps(catalog),
        "form_data": form_data,
        "errors": errors,
    })


# =========================================================
# RECEIPT
# =========================================================

@company_password_required
def order_receipt_view(request, order_id):
    order = get_object_or_404(
        Order,
        pk=order_id,
        branch=request.current_branch,
    )

    return render(request, "order_receipt.html", {
        **_branch_context(request),
        "order": order,
    })


# =========================================================
# ORDER RECORDS
# =========================================================

@company_password_required
def records_view(request):
    branch = request.current_branch

    orders = (
        Order.objects.filter(branch=branch)
        .prefetch_related("garments")
        .order_by("-created_at", "-id")
    )

    for order in orders:
        order.record_items = list(order.garments.all())

        if not order.record_items:
            order.record_items = parse_garments(
                order.items_brought,
                order.service_needed,
                branch,
            )

    grand_total = Order.objects.filter(branch=branch).aggregate(
        amount=Sum(_total_amount_expression())
    )["amount"] or Decimal("0.00")

    return render(request, "records.html", {
        **_branch_context(request),
        "orders": orders,
        "grand_total": grand_total,
    })



# =========================================================
# DELETE ORDER (PASSWORD PROTECTED)
# =========================================================

import secrets
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.shortcuts import get_object_or_404

@company_password_required
@require_POST
def order_delete_view(request, order_id):
    branch = request.current_branch

    entered_password = request.headers.get(
        "X-Delete-Password", ""
    )

    if not secrets.compare_digest(
        entered_password,
        "SOFTCEO2026"
    ):
        return JsonResponse({
            "success": False,
            "message": "Incorrect password."
        }, status=403)

    order = get_object_or_404(
        Order,
        pk=order_id,
        branch=branch
    )

    order_number = order.pk
    order.delete()

    return JsonResponse({
        "success": True,
        "message": f"Order #{order_number} permanently deleted."
    })
# =========================================================
# EDIT ORDER
# =========================================================

@company_password_required
@transaction.atomic
def order_edit_view(request, order_id):
    branch = request.current_branch

    order = get_object_or_404(
        Order,
        pk=order_id,
        branch=branch,
    )

    catalog = _get_edit_garment_catalog(branch)

    service_choices = [
        ("WASHING", "Washing"),
        ("IRONING", "Ironing"),
        ("WASH_IRON", "Washing + Ironing"),
        ("STARCHING", "Starching"),
        ("STARCHING_IRON", "Starching + Ironing"),
        ("STARCHING_WASH", "Starching + Washing"),
    ]

    if request.method == "POST":
        old_items = list(order.garments.all())
        old_prices = {}

        for old in old_items:
            key = (old.garment_name.strip().lower(), old.service)
            old_prices.setdefault(key, []).append(old.unit_price)

        customer_name = request.POST.get("customer_name", "").strip()
        customer_phone = request.POST.get("customer_phone", "").strip()

        if not customer_name or not customer_phone:
            messages.error(request, "Customer name and phone are required.")
            return redirect("orders:order_edit", order_id=order.pk)

        service_needed = request.POST.get(
            "service_needed",
            order.service_needed,
        )

        if service_needed not in dict(Order.Service.choices):
            messages.error(request, "Invalid service selected.")
            return redirect("orders:order_edit", order_id=order.pk)

        fulfillment_type = request.POST.get(
            "fulfillment_type",
            order.fulfillment_type,
        )

        valid_fulfillment_types = {
            "SHOP", "PICKUP", "DELIVERY", "PICKUP_DELIVERY"
        }

        if fulfillment_type not in valid_fulfillment_types:
            messages.error(request, "Invalid pickup/delivery option.")
            return redirect("orders:order_edit", order_id=order.pk)

        order.customer_name = customer_name
        order.customer_phone = customer_phone
        order.service_needed = service_needed
        order.is_urgent = request.POST.get("is_urgent") == "on"
        order.express_fee = _parse_decimal(request.POST.get("express_fee"))
        order.discount = _parse_decimal(request.POST.get("discount"))
        order.fulfillment_type = fulfillment_type
        order.fulfillment_fee = _parse_decimal(
            request.POST.get("fulfillment_fee")
        )

        if not order.is_urgent:
            order.express_fee = Decimal("0.00")

        if fulfillment_type == "SHOP":
            order.fulfillment_fee = Decimal("0.00")

        def get_form_list(*names):
            for field_name in names:
                values = request.POST.getlist(field_name)
                if values:
                    return values
            return []

        names = get_form_list("garment_name[]", "garment_name")
        services = get_form_list("service[]", "service")
        quantities = get_form_list("quantity[]", "quantity")

        saved_items = []
        subtotal = Decimal("0.00")

        for index, raw_name in enumerate(names):
            name = raw_name.strip()

            if name not in catalog:
                messages.error(request, f"Unknown garment: {name}.")
                return redirect("orders:order_edit", order_id=order.pk)

            service = (
                services[index].strip()
                if index < len(services)
                else ""
            )

            if service not in SERVICE_PRICE_FIELDS:
                messages.error(request, f"Invalid service for {name}.")
                return redirect("orders:order_edit", order_id=order.pk)

            try:
                quantity = max(1, int(quantities[index]))
            except (ValueError, IndexError, TypeError):
                quantity = 1

            key = (name.lower(), service)

            if old_prices.get(key):
                unit_price = old_prices[key].pop(0)
            else:
                unit_price = get_current_garment_price(
                    name,
                    service,
                    branch,
                )

            if unit_price is None:
                messages.error(
                    request,
                    f"No price is available for {name} ({service}).",
                )
                return redirect("orders:order_edit", order_id=order.pk)

            line_total = unit_price * quantity
            subtotal += line_total

            saved_items.append({
                "garment_name": name,
                "service": service,
                "quantity": quantity,
                "unit_price": unit_price,
                "line_total": line_total,
            })

        if not saved_items:
            messages.error(request, "An order must contain at least one garment.")
            return redirect("orders:order_edit", order_id=order.pk)

        order.subtotal = subtotal
        order.items_brought = "\n".join(
            f'{item["quantity"]}x {item["garment_name"]} '
            f'({item["service"]})'
            for item in saved_items
        )

        order.save()
        _save_order_garments(order, saved_items)

        messages.success(request, "Order updated successfully.")
        return redirect("orders:records")

    garments = list(order.garments.all())

    if not garments and order.items_brought:
        garments = parse_garments(
            order.items_brought,
            order.service_needed,
            branch,
        )

    return render(request, "order_edit.html", {
        **_branch_context(request),
        "order": order,
        "garments": garments,
        "garment_catalog": catalog,
        "service_choices": service_choices,
    })


# =========================================================
# PAYMENT STATUS
# =========================================================

@company_password_required
@require_POST
def toggle_payment_view(request, order_id):
    order = get_object_or_404(
        Order,
        pk=order_id,
        branch=request.current_branch,
    )

    if order.balance > 0:
        order.amount_paid = order.total_amount
        messages.success(request, f"Order #{order.pk} marked as Paid.")
    else:
        order.amount_paid = Decimal("0.00")
        messages.success(request, f"Order #{order.pk} marked as Unpaid.")

    order.save()

    return redirect("orders:records")


# =========================================================
# EXPENSES
# =========================================================

@company_password_required
def expenses_view(request):
    branch = request.current_branch

    expenses = Expense.objects.filter(
        branch=branch
    ).order_by("-date", "-created_at")

    total_expenses = expenses.aggregate(
        total=Sum("amount")
    )["total"] or Decimal("0.00")

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()
        amount_input = request.POST.get("amount", "").strip()
        expense_date = parse_date(request.POST.get("date", ""))
        who_collected = request.POST.get("who_collected", "").strip()

        try:
            amount = Decimal(amount_input)
            if not amount.is_finite():
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            amount = Decimal("-1")

        if not name or not who_collected or not expense_date:
            messages.error(request, "Please complete all required fields.")

        elif amount <= 0:
            messages.error(request, "Enter a valid expense amount.")

        else:
            Expense.objects.create(
                branch=branch,
                name=name,
                description=description,
                amount=amount,
                date=expense_date,
                who_collected=who_collected,
            )

            messages.success(request, "Expense added successfully.")
            return redirect("orders:expenses")

    return render(request, "expenses.html", {
        **_branch_context(request),
        "expenses": expenses,
        "total_expenses": total_expenses,
    })


@company_password_required
def expense_edit_view(request, expense_id):
    expense = get_object_or_404(
        Expense,
        pk=expense_id,
        branch=request.current_branch,
    )

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()
        amount_input = request.POST.get("amount", "").strip()
        expense_date = parse_date(request.POST.get("date", ""))
        who_collected = request.POST.get("who_collected", "").strip()

        try:
            amount = Decimal(amount_input)
            if not amount.is_finite():
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            amount = Decimal("-1")

        if not name or not who_collected or not expense_date:
            messages.error(request, "Please complete all required fields.")

        elif amount <= 0:
            messages.error(request, "Enter a valid expense amount.")

        else:
            expense.name = name
            expense.description = description
            expense.amount = amount
            expense.date = expense_date
            expense.who_collected = who_collected
            expense.save()

            messages.success(request, "Expense updated successfully.")
            return redirect("orders:expenses")

    expenses = Expense.objects.filter(
        branch=request.current_branch
    ).order_by("-date", "-created_at")
    total_expenses = expenses.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    return render(request, "expenses.html", {
        **_branch_context(request),
        "expenses": expenses,
        "total_expenses": total_expenses,
        "expense": expense,
    })


@company_password_required
@require_POST
def expense_delete_view(request, expense_id):
    expense = get_object_or_404(
        Expense,
        pk=expense_id,
        branch=request.current_branch,
    )

    expense.delete()
    messages.success(request, "Expense deleted successfully.")

    return redirect("orders:expenses")


# =========================================================
# SETTINGS AND BRANCH ACCOUNT MANAGEMENT
# =========================================================

@company_password_required
def company_settings_view(request):
    branch = request.current_branch
    unlocked = settings_unlocked(request, branch)

    if request.method == "POST":
        action = request.POST.get("action", "")

        if action == "unlock":
            password = request.POST.get("settings_password", "")

            if check_password(password, SETTINGS_PASSWORD_HASH):
                request.session["soft_laundry_settings_unlocked_branch_id"] = branch.pk
                messages.success(request, "Settings unlocked.")
            else:
                messages.error(request, "Incorrect Settings password.")

            return redirect("orders:settings")

        if action == "lock":
            request.session.pop("soft_laundry_settings_unlocked_branch_id", None)
            messages.success(request, "Settings locked.")
            return redirect("orders:settings")

        if not unlocked:
            messages.error(request, "Enter the Settings password first.")
            return redirect("orders:settings")

        if action == "create_branch":
            name = request.POST.get("branch_name", "").strip()
            code = request.POST.get("branch_code", "").strip()
            password = request.POST.get("branch_password", "")
            confirm_password = request.POST.get(
                "confirm_branch_password", ""
            )

            if not name:
                messages.error(request, "Enter the new branch name.")

            elif not password or len(password) < 8:
                messages.error(
                    request,
                    "The branch password must contain at least 8 characters.",
                )

            elif password != confirm_password:
                messages.error(request, "The branch passwords do not match.")

            else:
                if not code:
                    code = slugify(name)

                code = slugify(code)

                if not code:
                    messages.error(request, "Enter a valid branch code.")
                    return redirect("orders:settings")

                if Branch.objects.filter(code__iexact=code).exists():
                    messages.error(request, "That branch code is already in use.")
                    return redirect("orders:settings")

                Branch.objects.create(
                    name=name,
                    code=code,
                    password_hash=make_password(password),
                )

                messages.success(
                    request,
                    f"Branch account '{name}' created successfully.",
                )

            return redirect("orders:settings")

        if action == "change_branch_password":
            current_password = request.POST.get("current_password", "")
            new_password = request.POST.get("new_password", "")
            confirm_password = request.POST.get("confirm_password", "")

            if not check_password(current_password, branch.password_hash):
                messages.error(request, "Current branch password is incorrect.")

            elif len(new_password) < 8:
                messages.error(
                    request,
                    "The new branch password must contain at least 8 characters.",
                )

            elif new_password != confirm_password:
                messages.error(request, "The new passwords do not match.")

            elif check_password(new_password, branch.password_hash):
                messages.error(
                    request,
                    "Choose a password different from the current password.",
                )

            else:
                branch.password_hash = make_password(new_password)
                branch.save(update_fields=["password_hash"])
                messages.success(request, "Branch password changed successfully.")

            return redirect("orders:settings")

    branches = Branch.objects.all().order_by("name") if unlocked else []

    return render(request, "settings.html", {
        **_branch_context(request),
        "unlocked": unlocked,
        "branches": branches,
    })


def settings_unlocked(request, branch=None):
    if is_master_admin(request):
        return True
    branch = branch or get_current_branch(request)
    return bool(
        branch
        and str(request.session.get("soft_laundry_settings_unlocked_branch_id")) == str(branch.pk)
    )


def price_list_unlocked(request, branch=None):
    if is_master_admin(request):
        return True
    branch = branch or get_current_branch(request)
    return bool(
        branch
        and str(request.session.get("soft_laundry_price_unlocked_branch_id")) == str(branch.pk)
    )

def master_admin_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.session.get("soft_laundry_master_admin_authenticated"):
            return redirect("orders:login")
        return view_func(request, *args, **kwargs)
    return wrapper


def logout_view(request):
    request.session.flush()
    return redirect("orders:login")


@master_admin_required
def master_admin_dashboard(request):
    today = timezone.localdate()
    selected_branch = None

    selected_branch_id = request.session.get(
        "soft_laundry_master_selected_branch_id"
    )

    if selected_branch_id:
        selected_branch = Branch.objects.filter(
            pk=selected_branch_id
        ).first()

    # Monthly statistics across all branches.
    branches = Branch.objects.annotate(
        monthly_orders=Count(
            "orders",
            filter=Q(
                orders__created_at__year=today.year,
                orders__created_at__month=today.month,
            ),
        ),
        monthly_sales=Sum(
            _total_amount_expression("orders__"),
            filter=Q(
                orders__created_at__year=today.year,
                orders__created_at__month=today.month,
            ),
        ),
    ).order_by("name")

    branch_statistics = []

    for branch in branches:
        branch_statistics.append({
            "branch": branch,
            "orders": branch.monthly_orders or 0,
            "sales": branch.monthly_sales or Decimal("0.00"),
        })

    total_orders = sum(item["orders"] for item in branch_statistics)
    total_sales = sum(
        (item["sales"] for item in branch_statistics),
        Decimal("0.00"),
    )

    most_orders = max(
        branch_statistics,
        key=lambda item: item["orders"],
        default=None,
    )

    fewest_orders = min(
        branch_statistics,
        key=lambda item: item["orders"],
        default=None,
    )

    highest_sales = max(
        branch_statistics,
        key=lambda item: item["sales"],
        default=None,
    )

    lowest_sales = min(
        branch_statistics,
        key=lambda item: item["sales"],
        default=None,
    )

    if request.method == "POST":
        action = request.POST.get("action", "").strip()

        # SELECT BRANCH
        if action == "select_branch":
            branch_code = request.POST.get("branch_code", "").strip()

            branch = Branch.objects.filter(
                code__iexact=branch_code
            ).first()

            if branch:
                request.session[
                    "soft_laundry_master_selected_branch_id"
                ] = branch.pk

                messages.success(
                    request,
                    f"{branch.name} selected. You can now manage this branch."
                )
            else:
                messages.error(
                    request,
                    "That branch code does not exist."
                )

            return redirect("orders:master_admin_dashboard")

        # CREATE BRANCH
        elif action == "create_branch":
            name = request.POST.get("branch_name", "").strip()
            code = request.POST.get("branch_code", "").strip()
            password = request.POST.get("branch_password", "").strip()
            confirm = request.POST.get("confirm_password", "").strip()

            if not name or not code or not password:
                messages.error(
                    request,
                    "Complete all branch creation fields."
                )

            elif password != confirm:
                messages.error(
                    request,
                    "The branch passwords do not match."
                )

            elif Branch.objects.filter(code__iexact=code).exists():
                messages.error(
                    request,
                    "That branch code already exists."
                )

            else:
                Branch.objects.create(
                    name=name,
                    code=slugify(code).upper(),
                    password_hash=make_password(password),
                    is_active=True,
                )

                messages.success(
                    request,
                    "Branch created successfully."
                )

            return redirect("orders:master_admin_dashboard")

        # BRANCH MANAGEMENT
        elif action in (
            "toggle_branch",
            "reset_password",
            "delete_branch",
        ):
            branch_code = request.POST.get(
                "branch_code", ""
            ).strip()

            branch = Branch.objects.filter(
                code__iexact=branch_code
            ).first()

            if not branch:
                messages.error(
                    request,
                    "Enter the correct code for the branch you want to manage."
                )
                return redirect("orders:master_admin_dashboard")

            selected_id = request.session.get(
                "soft_laundry_master_selected_branch_id"
            )

            if str(selected_id) != str(branch.pk):
                messages.error(
                    request,
                    "Select this branch using its code before managing it."
                )
                return redirect("orders:master_admin_dashboard")

            # ACTIVATE / DEACTIVATE BRANCH
            if action == "toggle_branch":
                branch.is_active = not branch.is_active

                branch.save(
                    update_fields=["is_active"]
                )

                status = (
                    "activated"
                    if branch.is_active
                    else "deactivated"
                )

                messages.success(
                    request,
                    f"{branch.name} has been {status}."
                )

            # RESET BRANCH PASSWORD
            elif action == "reset_password":
                new_password = request.POST.get(
                    "new_password", ""
                ).strip()

                confirm = request.POST.get(
                    "confirm_password", ""
                ).strip()

                if len(new_password) < 8:
                    messages.error(
                        request,
                        "Password must contain at least 8 characters."
                    )

                elif new_password != confirm:
                    messages.error(
                        request,
                        "The passwords do not match."
                    )

                else:
                    branch.password_hash = make_password(
                        new_password
                    )

                    branch.save(
                        update_fields=["password_hash"]
                    )

                    messages.success(
                        request,
                        f"The password for {branch.name} has been reset."
                    )

            # PERMANENTLY DELETE BRANCH
            elif action == "delete_branch":
                linked_records = []

                for relation in branch._meta.related_objects:
                    related_model = relation.related_model
                    related_field = relation.field.name

                    if related_model._default_manager.filter(
                        **{related_field: branch}
                    ).exists():
                        linked_records.append(
                            related_model._meta.verbose_name_plural
                        )

                if linked_records:
                    messages.error(
                        request,
                        "This branch cannot be deleted because it has "
                        "linked records: "
                        + ", ".join(linked_records)
                        + ". Deactivate it instead to preserve its history."
                    )

                else:
                    branch_name = branch.name

                    branch.delete()

                    request.session.pop(
                        "soft_laundry_master_selected_branch_id",
                        None,
                    )

                    messages.success(
                        request,
                        f"{branch_name} has been permanently deleted."
                    )

            return redirect("orders:master_admin_dashboard")

        # LEAVE SELECTED BRANCH
        elif action == "leave_branch":
            request.session.pop(
                "soft_laundry_master_selected_branch_id",
                None,
            )

            messages.success(
                request,
                "You have left the selected branch."
            )

            return redirect("orders:master_admin_dashboard")

    return render(
        request,
        "master_admin_dashboard.html",
        {
            "branches": branches,
            "branch_statistics": branch_statistics,
            "total_orders": total_orders,
            "total_sales": total_sales,
            "most_orders": most_orders,
            "fewest_orders": fewest_orders,
            "highest_sales": highest_sales,
            "lowest_sales": lowest_sales,
            "selected_branch": selected_branch,
            "month_name": today.strftime("%B %Y"),
        },
    )

from django.shortcuts import get_object_or_404, render

@company_password_required
def print_order_list_view(request, order_id):
    branch = request.current_branch

    order = get_object_or_404(
        Order.objects.prefetch_related("garments"),
        pk=order_id,
        branch=branch
    )

    return render(request, "print_order_list.html", {
        "order": order,
        "garments": order.garments.all(),
    })

