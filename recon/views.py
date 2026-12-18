import os
import re
import ipaddress
import socket
import subprocess
from django.urls import path
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST
from django.contrib import messages

from playwright.sync_api import sync_playwright

from .models import Scan



import shutil
from pathlib import Path
from django.conf import settings


def delete_old_screenshots():
    screenshot_dir = Path(settings.MEDIA_ROOT) / "screenshots"

    if screenshot_dir.exists():
        shutil.rmtree(screenshot_dir)

    screenshot_dir.mkdir(parents=True, exist_ok=True)

def public_host(host):
    try:
        addresses = socket.getaddrinfo(
            host, None, type=socket.SOCK_STREAM
        )

        ips = {
            ipaddress.ip_address(item[4][0])
            for item in addresses
        }

        return bool(ips) and all(
            ip.is_global for ip in ips
        )

    except (socket.gaierror, ValueError):
        return False


def enumerate_domains(domain):
    results = set()

    output_dir = Path(settings.BASE_DIR) / "scan_tmp"
    output_dir.mkdir(exist_ok=True)

    amass_file = output_dir / "amass.txt"
    sublist_file = output_dir / "sublist.txt"

    commands = [
        [
            "amass", "enum", "-passive",
            "-d", domain,
            "-o", str(amass_file)
        ],
        [
            "python", "Sublist3r/sublist3r.py",
            "-d", domain,
            "-o", str(sublist_file)
        ]
    ]

    for command in commands:
        try:
            subprocess.run(
                command,
                cwd=settings.BASE_DIR,
                timeout=300,
                check=False,
                capture_output=True,
                text=True
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

    for file in [amass_file, sublist_file]:
        if file.exists():
            for line in file.read_text(
                errors="ignore"
            ).splitlines():
                host = line.strip().lower().rstrip(".")

                if (
                    host == domain
                    or host.endswith("." + domain)
                ):
                    results.add(host)

    results.add(domain)

    return sorted(results)


def capture_screenshot(host, scan_id):
    if not public_host(host):
        return None

    screenshot_dir = (
        Path(settings.MEDIA_ROOT) / "screenshots"
    )
    screenshot_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{scan_id}_{host.replace('.', '_')}.png"
    filepath = screenshot_dir / filename

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        chromium_devices = [
        device for device in p.devices.values()
        if device.get("default_browser_type") == "chromium"
        ]
        random_device = random.choice(chromium_devices)
        context = browser.new_context(**random_device)

        try:
            page = browser.new_page(
                viewport={"width": 1440, "height": 900}
            )

            for scheme in ["https", "http"]:
                try:
                    response = page.goto(
                        f"{scheme}://{host}",
                        wait_until="domcontentloaded",
                        timeout=12000
                    )

                   
                    page.screenshot(
                            path=str(filepath),
                            full_page=True,
                            timeout=10000
                        )
                    return f"screenshots/{filename}"    

                except Exception:
                    continue

        finally:
            browser.close()

    return None


def index(request):
    scans = Scan.objects.order_by("-created_at")

    selected = None
    screenshot = None

    scan_id = request.GET.get("scan")
    host = request.GET.get("host")

    if scan_id:
        selected = get_object_or_404(Scan, pk=scan_id)

        if host in selected.hosts:
            screenshot = capture_screenshot(host, selected.pk)

    return render(request, "index.html", {
        "scans": scans,
        "selected": selected,
        "screenshot": screenshot,
    })


@require_POST
def start_scan(request):
    domain = request.POST.get("domain", "").strip().lower()
    delete_old_screenshots()
    scan = Scan.objects.create(domain=domain)

    scan.hosts = enumerate_domains(domain)
    scan.save()

    return redirect(f"/?scan={scan.pk}")



urlpatterns = [
    path('', index, name='index'),
    path('scan/', start_scan, name='start_scan'),
]