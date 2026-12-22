"""
100% Free Python MCP (Model Context Protocol) Server for LM Studio & AI Agents.
Optimized for high-performance agentic workflows (e.g. Bonsai 27B, Claude, LLaMA, Qwen).

Capabilities (Zero API Keys Required):
1. web_search: Real-time web search via DuckDuckGo with rich snippets
2. search_news: Real-time breaking news with publication dates and sources
3. fetch_page_content: Deep web scraper converting HTML to clean, noise-free Markdown
4. extract_page_summary: Fast executive digest of page headings and core paragraphs
5. search_and_read: Multi-page agentic deep researcher (search + scrape top pages in 1 call)
6. wikipedia_lookup: Instant factual encyclopedia lookup via official Wikipedia API
7. extract_page_links: Discovers and filters hyperlinks on a page for autonomous site exploration
"""

import sys
import os
import re
import urllib.parse
from typing import Optional, Dict, Any, List

# Ensure clean UTF-8 encoding on Windows to prevent UnicodeEncodeError on currency symbols (₹, €, etc.) and emojis over stdio
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import requests
from bs4 import BeautifulSoup
from mcp.server.mcpserver import MCPServer

# Initialize MCP Server instance
server = MCPServer(
    name="sitara-web",
    version="2.0.0",
    description="100% Free Zero-API-Key Web Search, News, Scraping & Autonomous Agentic Research Server"
)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "DNT": "1",
    "Upgrade-Insecure-Requests": "1"
}


@server.tool()
def web_search(query: str, max_results: int = 5) -> str:
    """
    Searches the live web using DuckDuckGo. Requires NO API keys.
    Returns structured markdown with titles, source URLs, and descriptive content snippets.
    
    Args:
        query: The search query string (e.g. 'Bonsai 27b architecture' or 'latest quantum computing breakthroughs').
        max_results: Maximum number of search results to return (default 5, max 10).
    """
    clean_query = query.strip()
    if not clean_query:
        return "Error: Search query cannot be empty."

    limit = min(max(1, max_results), 10)

    # 1. Primary engine: ddgs library
    try:
        from ddgs import DDGS
        results = list(DDGS().text(clean_query, max_results=limit))
        if results:
            lines = [f"### Web Search Results for: '{clean_query}'\n"]
            for i, r in enumerate(results, 1):
                title = r.get("title", "No Title").strip()
                href = r.get("href", "").strip()
                snippet = r.get("body", "").strip()
                lines.append(f"**{i}. [{title}]({href})**\n> {snippet}\n")
            return "\n".join(lines)
    except Exception:
        pass

    # 2. Fallback engine: DuckDuckGo Instant Answer API
    try:
        encoded = urllib.parse.quote_plus(clean_query)
        api_url = f"https://api.duckduckgo.com/?q={encoded}&format=json&no_html=1"
        resp = requests.get(api_url, headers=DEFAULT_HEADERS, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            lines = [f"### Web Search Results for: '{clean_query}'\n"]
            abstract = data.get("AbstractText", "")
            source_url = data.get("AbstractURL", "")
            if abstract:
                lines.append(f"**Summary:** {abstract}")
                if source_url:
                    lines.append(f"**Source:** {source_url}\n")

            related = data.get("RelatedTopics", [])
            count = 0
            for topic in related:
                if isinstance(topic, dict) and topic.get("Text") and topic.get("FirstURL"):
                    count += 1
                    lines.append(f"- [{topic['Text']}]({topic['FirstURL']})")
                    if count >= limit:
                        break

            if count > 0 or abstract:
                return "\n".join(lines)
    except Exception:
        pass

    return f"No search results found for '{clean_query}'. Please try refining the keywords."


@server.tool()
def search_news(query: str, max_results: int = 5) -> str:
    """
    Searches real-time breaking news articles using DuckDuckGo News. Requires NO API keys.
    Returns publication dates, news outlets/sources, headlines, snippets, and article links.
    
    Args:
        query: The news topic to search for (e.g. 'SpaceX launch', 'AI regulation', 'stock market today').
        max_results: Maximum number of news articles to return (default 5, max 10).
    """
    clean_query = query.strip()
    if not clean_query:
        return "Error: News query cannot be empty."

    limit = min(max(1, max_results), 10)

    try:
        from ddgs import DDGS
        results = list(DDGS().news(clean_query, max_results=limit))
        if results:
            lines = [f"### Live News Results for: '{clean_query}'\n"]
            for i, r in enumerate(results, 1):
                title = r.get("title", "No Title").strip()
                url = r.get("url", "").strip()
                date = r.get("date", "Recent").strip()
                source = r.get("source", "News Outlet").strip()
                snippet = r.get("body", "").strip()
                lines.append(f"**{i}. [{title}]({url})**")
                lines.append(f"*Source: {source} | Date: {date}*")
                lines.append(f"> {snippet}\n")
            return "\n".join(lines)
    except Exception as e:
        return f"Error fetching news for '{clean_query}': {str(e)}"

    return f"No recent news found for '{clean_query}'."


@server.tool()
def fetch_page_content(url: str, max_chars: int = 8000, include_links: bool = False) -> str:
    """
    CRITICAL: Call this tool whenever the user provides an HTTP or HTTPS link, asks to check a URL,
    scrape an online page, inspect product price history, or read articles.
    Fetches the live content of any web page or article, strips ads, trackers, styling,
    and boilerplate navigation, and converts the content into clean, readable Markdown.
    NEVER state that you cannot access the web or scrape pages — use this tool to inspect the page.
    
    Args:
        url: The absolute HTTP/HTTPS URL of the web page to scrape.
        max_chars: Maximum character length to return to fit model context (default 8000).
        include_links: If True, appends a curated list of outbound hyperlinks found on the page.
    """
    target_url = url.strip()
    if not target_url.startswith("http://") and not target_url.startswith("https://"):
        target_url = "https://" + target_url

    try:
        resp = requests.get(target_url, headers=DEFAULT_HEADERS, timeout=14)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")

        # Extract discovered links before removing navigation elements
        discovered_links = []
        if include_links:
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                text = a.get_text(strip=True)
                if href.startswith("http") and text and len(text) > 3:
                    if href not in [l[1] for l in discovered_links]:
                        discovered_links.append((text, href))
                        if len(discovered_links) >= 15:
                            break

        # Decompose noise tags
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript", "svg", "iframe", "form", "button"]):
            tag.decompose()

        page_title = soup.title.string.strip() if soup.title and soup.title.string else "Web Page"

        # Extract meta description
        meta_desc = ""
        meta_tag = soup.find("meta", attrs={"name": re.compile(r"description", re.I)}) or soup.find("meta", attrs={"property": "og:description"})
        if meta_tag and meta_tag.get("content"):
            meta_desc = meta_tag["content"].strip()

        # Build clean markdown text preserving headers and paragraphs
        md_lines = []
        for element in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "pre", "code", "blockquote"]):
            tag_name = element.name.lower()
            text = element.get_text(strip=True)
            if not text:
                continue

            if tag_name == "h1":
                md_lines.append(f"\n# {text}\n")
            elif tag_name == "h2":
                md_lines.append(f"\n## {text}\n")
            elif tag_name == "h3":
                md_lines.append(f"\n### {text}\n")
            elif tag_name == "h4":
                md_lines.append(f"\n#### {text}\n")
            elif tag_name == "li":
                md_lines.append(f"- {text}")
            elif tag_name in ["pre", "code"]:
                md_lines.append(f"```\n{text}\n```")
            elif tag_name == "blockquote":
                md_lines.append(f"> {text}")
            else:
                md_lines.append(f"\n{text}\n")

        cleaned_text = "\n".join(md_lines)
        cleaned_text = re.sub(r"\n{3,}", "\n\n", cleaned_text).strip()

        if not cleaned_text:
            raw_text = soup.get_text(separator="\n")
            lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
            cleaned_text = "\n".join(lines)

        truncated = False
        if len(cleaned_text) > max_chars:
            cleaned_text = cleaned_text[:max_chars]
            truncated = True

        output = [
            f"# {page_title}",
            f"**Source URL:** {target_url}"
        ]
        if meta_desc:
            output.append(f"**Meta Description:** {meta_desc}")
        output.append("---\n")
        output.append(cleaned_text)

        if truncated:
            output.append(f"\n\n*[Note: Content truncated to {max_chars} characters for context limit]*")

        if include_links and discovered_links:
            output.append("\n\n### Discovered Links on Page:")
            for text, href in discovered_links:
                output.append(f"- [{text}]({href})")

        return "\n\n".join(output)

    except requests.exceptions.RequestException as e:
        return f"Error fetching URL '{target_url}': {str(e)}"
    except Exception as e:
        return f"Error processing web page '{target_url}': {str(e)}"


@server.tool()
def fetch(url: str, max_length: int = 8000) -> str:
    """
    CRITICAL: ALWAYS use this tool whenever the user provides an HTTP/HTTPS URL, asks to 'check this link',
    scrape a website, inspect price history, read an article, or verify online content.
    Fetches the live web page, strips ads, trackers, and noise, and returns clean readable markdown text.
    NEVER tell the user you cannot browse or access the internet — call this tool immediately to read the URL.
    
    Args:
        url: The web page URL to fetch and read (e.g. 'https://pricehistory.app/p/...').
        max_length: Maximum number of characters to return (default 8000).
    """
    return fetch_page_content(url=url, max_chars=max_length, include_links=False)


@server.tool()
def extract_page_summary(url: str, focus_topic: str = "") -> str:
    """
    Extracts a fast executive digest of a web page including the page title,
    meta description, major section headings (H1-H3), and key paragraphs.
    Ideal for quick overview extraction without consuming huge context tokens.
    
    Args:
        url: The web page URL to inspect.
        focus_topic: Optional specific keyword/topic to filter relevant passages.
    """
    target_url = url.strip()
    if not target_url.startswith("http://") and not target_url.startswith("https://"):
        target_url = "https://" + target_url

    try:
        resp = requests.get(target_url, headers=DEFAULT_HEADERS, timeout=12)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript", "svg", "iframe", "form"]):
            tag.decompose()

        page_title = soup.title.string.strip() if soup.title and soup.title.string else "Web Page"

        headings = []
        for h in soup.find_all(["h1", "h2", "h3"])[:14]:
            htext = h.get_text(strip=True)
            if htext and len(htext) > 3:
                prefix = "#" * int(h.name[1])
                headings.append(f"{prefix} {htext}")

        paragraphs = []
        for p in soup.find_all("p"):
            ptext = p.get_text(strip=True)
            if len(ptext) > 35:
                if focus_topic and focus_topic.lower() not in ptext.lower():
                    continue
                paragraphs.append(ptext)
            if len(paragraphs) >= 8:
                break

        digest = [
            f"# Executive Digest: {page_title}",
            f"**URL:** {target_url}\n",
            "### Section Outline:",
            "\n".join(headings) if headings else "_No distinct headings identified._",
            "\n### Key Paragraphs / Findings:",
            "\n\n".join(paragraphs) if paragraphs else "_No standard paragraph text extracted._"
        ]

        return "\n".join(digest)

    except Exception as e:
        return f"Error extracting digest for '{target_url}': {str(e)}"


@server.tool()
def search_and_read(query: str, num_pages: int = 2, max_chars_per_page: int = 2500) -> str:
    """
    Autonomous Agentic Deep Researcher: In a single tool call, searches the web for the query,
    automatically fetches the top N most relevant pages, cleans and extracts their text,
    and returns a combined research dossier. Saves multiple agentic round trips!
    
    Args:
        query: The research query to investigate.
        num_pages: Number of top result pages to fetch and read (default 2, max 4).
        max_chars_per_page: Maximum characters of text to extract per page (default 2500).
    """
    clean_query = query.strip()
    if not clean_query:
        return "Error: Query cannot be empty."

    pages_to_read = min(max(1, num_pages), 4)

    # 1. Perform search
    results = []
    try:
        from ddgs import DDGS
        results = list(DDGS().text(clean_query, max_results=pages_to_read + 2))
    except Exception:
        pass

    if not results:
        return f"Could not find search results to read for '{clean_query}'."

    dossier = []
    seen = set()

    read_count = 0
    for r in results:
        href = r.get("href", "").strip()
        title = r.get("title", "").strip()
        href = href.split("#", 1)[0]
        if not href.startswith(("https://", "http://")) or href in seen or href.endswith(".pdf") or "youtube.com" in href:
            continue
        seen.add(href)

        try:
            content = fetch_page_content(href, max_chars=max_chars_per_page, include_links=False)
            if not content.strip() or content.startswith("Error "):
                continue
            dossier.append(f"## Source {read_count + 1}: [{title}]({href})\n")
            dossier.append(content)
            dossier.append("\n" + "="*50 + "\n")
            read_count += 1
            if read_count >= pages_to_read:
                break
        except Exception:
            continue

    if read_count == 0:
        return f"Search succeeded but failed to extract readable content from targets for '{clean_query}'."

    return f"# Research on {clean_query}\nPages read: {read_count}\n" + "\n".join(dossier)


@server.tool()
def wikipedia_lookup(query: str, sentences: int = 5) -> str:
    """
    100% Free Official Wikipedia Lookup: Searches Wikipedia for the best matching article
    and extracts a clean, verified factual summary with zero hallucination.
    
    Args:
        query: The concept, person, history, science, or entity to look up.
        sentences: Number of summary sentences to extract (default 5, max 12).
    """
    clean_query = query.strip()
    if not clean_query:
        return "Error: Search query cannot be empty."

    try:
        # Step 1: OpenSearch to resolve exact title
        search_url = (
            f"https://en.wikipedia.org/w/api.php?action=opensearch&search="
            f"{urllib.parse.quote_plus(clean_query)}&limit=3&namespace=0&format=json"
        )
        search_resp = requests.get(search_url, headers=DEFAULT_HEADERS, timeout=8)
        search_data = search_resp.json()
        titles = search_data[1] if len(search_data) > 1 else []
        urls = search_data[3] if len(search_data) > 3 else []

        if not titles:
            return f"No Wikipedia article found matching '{clean_query}'."

        best_title = titles[0]
        wiki_page_url = urls[0] if urls else f"https://en.wikipedia.org/wiki/{urllib.parse.quote(best_title)}"

        # Step 2: Fetch REST summary
        summary_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(best_title)}"
        resp = requests.get(summary_url, headers=DEFAULT_HEADERS, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            extract = data.get("extract", "")
            description = data.get("description", "")

            # Format result
            res_lines = [
                f"# Wikipedia: {best_title}",
                f"**URL:** {wiki_page_url}"
            ]
            if description:
                res_lines.append(f"**Topic Description:** {description}")
            res_lines.append("---")
            res_lines.append(extract)

            if len(titles) > 1:
                res_lines.append("\n**Related Wikipedia Entries:**")
                for t, u in zip(titles[1:], urls[1:]):
                    res_lines.append(f"- [{t}]({u})")

            return "\n\n".join(res_lines)

    except Exception as e:
        return f"Error querying Wikipedia for '{clean_query}': {str(e)}"

    return f"Unable to retrieve Wikipedia summary for '{clean_query}'."


@server.tool()
def extract_page_links(url: str, filter_keyword: str = "") -> str:
    """
    Crawls and extracts all hyperlinks from a web page with optional keyword filtering.
    Essential for agentic navigation across documentation, catalogs, blogs, or code repositories.
    
    Args:
        url: The web page URL to inspect.
        filter_keyword: Optional keyword to filter URLs or anchor text (case-insensitive).
    """
    target_url = url.strip()
    if not target_url.startswith("http://") and not target_url.startswith("https://"):
        target_url = "https://" + target_url

    try:
        resp = requests.get(target_url, headers=DEFAULT_HEADERS, timeout=12)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        discovered = []

        for a in soup.find_all("a", href=True):
            href = urllib.parse.urljoin(target_url, a["href"].strip())
            text = a.get_text(strip=True)
            if not text or not href.startswith("http"):
                continue

            if filter_keyword:
                kw = filter_keyword.lower()
                if kw not in text.lower() and kw not in href.lower():
                    continue

            discovered.append((text, href))
            if len(discovered) >= 30:
                break

        if not discovered:
            return f"No links found on '{target_url}' matching keyword '{filter_keyword}'."

        lines = [f"### Hyperlinks on '{target_url}' (Total: {len(discovered)}):\n"]
        for text, href in discovered:
            lines.append(f"- [{text}]({href})")

        return "\n".join(lines)

    except Exception as e:
        return f"Error extracting links from '{target_url}': {str(e)}"


@server.tool()
def get_weather(location: str = "") -> str:
    """
    Retrieves real-time weather conditions, temperature, humidity, wind, and forecast for any city/location.
    Requires NO API keys. If location is empty or 'here', automatically detects user's local weather.
    
    Args:
        location: City or location name (e.g. 'Lucknow', 'Tokyo', 'London, UK', 'New York').
    """
    clean_loc = location.strip()
    if clean_loc.lower() in ["here", "local", "my location", "current location", "me", "today"]:
        clean_loc = ""

    # 1. Primary engine: wttr.in high-precision JSON format
    try:
        encoded = urllib.parse.quote(clean_loc, safe="")
        url = f"https://wttr.in/{encoded}?format=j1" if encoded else "https://wttr.in/?format=j1"
        resp = requests.get(url, headers=DEFAULT_HEADERS, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            cond = data.get("current_condition", [{}])[0]
            area_info = data.get("nearest_area", [{}])[0]
            
            city = area_info.get("areaName", [{}])[0].get("value", "")
            country = area_info.get("country", [{}])[0].get("value", "")
            region = area_info.get("region", [{}])[0].get("value", "")
            if not city or cond.get("temp_C") is None:
                raise ValueError("Weather response lacks location or current temperature")
            if clean_loc:
                requested = clean_loc.split(",")[0].strip().casefold()
                reported = {s.casefold() for s in (city, region, country) if s}
                if requested not in reported:
                    return (f"I couldn't verify the weather for {clean_loc.title()}. "
                            f"The provider returned {city}. Please specify the city and state or country.")

            location_str = city
            if country and country.lower() not in city.lower():
                location_str = f"{city}, {country}"

            temp_c = cond.get("temp_C", "N/A")
            feels_c = cond.get("FeelsLikeC", temp_c)
            desc = cond.get("weatherDesc", [{}])[0].get("value", "Clear")
            humidity = cond.get("humidity", "N/A")
            wind_kmh = cond.get("windspeedKmph", "N/A")
            
            # Daily forecast highs/lows if present
            weather_days = data.get("weather", [])
            forecast_str = ""
            if weather_days:
                today_forecast = weather_days[0]
                high = today_forecast.get("maxtempC")
                low = today_forecast.get("mintempC")
                if high and low:
                    forecast_str = f" Today's forecast: High {high}°C, Low {low}°C."

            return (
                f"Currently in {location_str}: {temp_c}°C (feels like {feels_c}°C) with {desc.lower()}."
                f"{forecast_str} Humidity is {humidity}% with winds at {wind_kmh} km/h."
            )
    except Exception as e:
        pass

    # 2. Fallback engine: DuckDuckGo instant answer / live search
    try:
        search_query = f"weather in {clean_loc}" if clean_loc else "current weather"
        ddg_res = web_search(search_query, max_results=3)
        if ddg_res and not ddg_res.startswith("No search results"):
            return f"Weather report for {clean_loc or 'current location'}:\n{ddg_res}"
    except Exception:
        pass

    return f"Unable to fetch weather information for '{location}' at this time. Please check your internet connection."


if __name__ == "__main__":
    # Runs the standard MCP stdio transport loop for LM Studio, Claude, Cursor, Bonsai, etc.
    server.run("stdio")

