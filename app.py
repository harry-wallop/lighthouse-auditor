import json
import os
import subprocess
import urllib.parse
from bs4 import BeautifulSoup
import pandas as pd
import requests
import streamlit as st
from pathlib import Path

OUTPUT_DIR = "./lighthouse_reports"
TIMEOUT = 10

os.makedirs(OUTPUT_DIR, exist_ok=True)


def normalize_url(url):
    """Normalize URLs by stripping fragments and trailing slashes."""
    parsed = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", "")
    )


def extract_links(url, domain, target_sections=None):
    """Extract internal links matching specific HTML structural containers."""
    if target_sections is None:
        target_sections = ["all"]

    found_urls = set()
    try:
        response = requests.get(
            url,
            timeout=TIMEOUT,
            headers={"User-Agent": "StreamlitLighthouseCrawler/1.0"},
        )
        if response.status_code != 200 or "text/html" not in response.headers.get(
            "Content-Type", ""
        ):
            return found_urls

        soup = BeautifulSoup(response.text, "html.parser")
        containers = []

        if "all" in target_sections:
            containers.extend(
                soup.find_all(["nav", "header"])
                + soup.find_all(class_=lambda c: c and "nav" in c.lower())
            )
            containers.extend(
                soup.find_all(["main", "article"])
                + soup.find_all(id=lambda i: i and "content" in i.lower())
            )
            containers.extend(
                soup.find_all(["footer"])
                + soup.find_all(class_=lambda c: c and "footer" in c.lower())
            )
        elif "nav_only" in target_sections:
            containers.extend(
                soup.find_all(["nav", "header"])
                + soup.find_all(class_=lambda c: c and "nav" in c.lower())
            )

        if not containers:
            containers = [soup]

        for container in containers:
            for anchor in container.find_all("a", href=True):
                href = anchor["href"]
                full_url = urllib.parse.urljoin(url, href)
                parsed = urllib.parse.urlparse(full_url)

                if parsed.netloc == domain and parsed.scheme in (
                    "http",
                    "https",
                ):
                    clean_url = normalize_url(full_url)
                    if clean_url:
                        found_urls.add(clean_url)

    except Exception as e:
        st.warning(f"Could not crawl {url}: {e}")

    return found_urls


def run_lighthouse(url):
    """Executes Lighthouse CLI on a target URL and captures full stdout/stderr logs."""
    LIGHTHOUSE_PATH = str(
    Path("C:/Users/harry/AppData/Roaming/npm/lighthouse.cmd"))

    safe_filename = (
        url.replace("https://", "")
        .replace("http://", "")
        .replace("/", "_")
        .strip("_")
    )
    base_output_path = os.path.join(OUTPUT_DIR, safe_filename)

    command = [
        LIGHTHOUSE_PATH,
        url,
        "--output=html",
        "--output=json",
        f"--output-path={base_output_path}",
        "--chrome-flags=--headless=new --no-sandbox --disable-gpu",
        "--quiet",
    ]

    try:
        # Capture stderr and stdout to log exact errors if Lighthouse fails
        result = subprocess.run(
            command, check=True, capture_output=True, text=True, shell=True
        )

        # Handle different output naming behavior across Lighthouse CLI versions
        json_path = f"{base_output_path}.report.json"
        if not os.path.exists(json_path):
            json_path = f"{base_output_path}.json"

        html_path = f"{base_output_path}.report.html"
        if not os.path.exists(html_path):
            html_path = f"{base_output_path}.html"

        if not os.path.exists(json_path):
            return {
                "Performance": None,
                "Accessibility": None,
                "Best Practices": None,
                "SEO": None,
                "Report Path": None,
                "Error": "Report file missing post-execution",
                "Log": result.stderr or result.stdout or "No log output recorded.",
            }

        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        categories = data.get("categories", {})
        return {
            "Performance": int(
                categories.get("performance", {}).get("score", 0) * 100
            ),
            "Accessibility": int(
                categories.get("accessibility", {}).get("score", 0) * 100
            ),
            "Best Practices": int(
                categories.get("best-practices", {}).get("score", 0) * 100
            ),
            "SEO": int(categories.get("seo", {}).get("score", 0) * 100),
            "Report Path": os.path.abspath(html_path),
            "Error": "Success",
            "Log": "Executed successfully.",
        }

    except subprocess.CalledProcessError as e:
        error_msg = e.stderr.strip() if e.stderr else "CLI failed with non-zero exit code"
        return {
            "Performance": None,
            "Accessibility": None,
            "Best Practices": None,
            "SEO": None,
            "Report Path": None,
            "Error": "CLI Failure",
            "Log": error_msg,
        }
    except Exception as e:
        return {
            "Performance": None,
            "Accessibility": None,
            "Best Practices": None,
            "SEO": None,
            "Report Path": None,
            "Error": "Exception",
            "Log": str(e),
        }


# --- STREAMLIT UI ---
st.set_page_config(
    page_title="Lighthouse Site Auditor", page_icon="⚡", layout="wide"
)

st.title("⚡ Automated Website Lighthouse Auditor")
st.write(
    "Discovers unique pages across **navigation, body, and footer**, extracts subpage navigation links, and audits each with Lighthouse."
)

target_url = st.text_input(
    "Enter Website URL:", placeholder="https://example.com"
)
start_audit = st.button("Start Audit", type="primary")

if start_audit:
    if not target_url:
        st.error("Please enter a valid URL.")
    else:
        domain = urllib.parse.urlparse(target_url).netloc
        if not domain:
            st.error("Invalid URL format. Please include http:// or https://")
        else:
            root_url = normalize_url(target_url)
            status_box = st.empty()
            progress_bar = st.progress(0)

            # Step 1: Discover Depth 1 URLs
            status_box.info(
                f"Crawling root page (nav, body, footer) for `{root_url}`..."
            )
            discovered_urls = set([root_url])
            depth_1_urls = extract_links(
                root_url, domain, target_sections=["all"]
            )
            discovered_urls.update(depth_1_urls)

            # Step 2: Discover Depth 2 URLs from Navigations
            status_box.info(
                f"Scanning subpage navigation links across {len(depth_1_urls)} discovered pages..."
            )
            depth_2_urls = set()
            for subpage in depth_1_urls:
                nav_links = extract_links(
                    subpage, domain, target_sections=["nav_only"]
                )
                depth_2_urls.update(nav_links)

            discovered_urls.update(depth_2_urls)
            total_urls = len(discovered_urls)
            status_box.success(
                f"Crawl finished. Discovered **{total_urls}** unique pages. Starting Lighthouse audits..."
            )

            # Step 3: Run Audits
            audit_results = []
            error_logs = {}
            sorted_urls = sorted(discovered_urls)

            for idx, page_url in enumerate(sorted_urls):
                status_box.text(
                    f"Auditing page ({idx + 1}/{total_urls}): {page_url}"
                )
                scores = run_lighthouse(page_url)

                result_entry = {
                    "URL": page_url,
                    "Status / Error": scores.get("Error"),
                    "Performance": scores.get("Performance"),
                    "Accessibility": scores.get("Accessibility"),
                    "Best Practices": scores.get("Best Practices"),
                    "SEO": scores.get("SEO"),
                    "Report": scores.get("Report Path"),
                }
                audit_results.append(result_entry)

                if scores.get("Error") != "Success":
                    error_logs[page_url] = scores.get("Log")

                progress_bar.progress((idx + 1) / total_urls)

            status_box.success("All Lighthouse audits completed!")

            # Step 4: Display Results Table
            df = pd.DataFrame(audit_results)

            st.subheader("Audit Results Summary")
            st.dataframe(
                df,
                column_config={
                    "URL": st.column_config.LinkColumn("Page URL"),
                    "Status / Error": st.column_config.TextColumn("Status / Error"),
                    "Performance": st.column_config.NumberColumn(
                        "Performance", format="%d pts"
                    ),
                    "Accessibility": st.column_config.NumberColumn(
                        "Accessibility", format="%d pts"
                    ),
                    "Best Practices": st.column_config.NumberColumn(
                        "Best Practices", format="%d pts"
                    ),
                    "SEO": st.column_config.NumberColumn(
                        "SEO", format="%d pts"
                    ),
                    "Report": st.column_config.LinkColumn(
                        "Local HTML Report"
                    ),
                },
                hide_index=True,
                use_container_width=True,
            )

            # Step 5: Display Error Logs Expander if failures occurred
            if error_logs:
                st.error(f"⚠️ {len(error_logs)} page audit(s) encountered errors.")
                with st.expander("🔍 Click to view detailed Error Logs"):
                    for failed_url, log in error_logs.items():
                        st.markdown(f"**URL:** `{failed_url}`")
                        st.code(log, language="shell")
            else:
                st.success("🎉 All audits completed with no execution errors!")

            # Option to download raw CSV
            csv_data = df.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="Download Results as CSV",
                data=csv_data,
                file_name="lighthouse_audit_results.csv",
                mime="text/csv",
            )