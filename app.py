from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

# Set a User-Agent header as required by Wikimedia API
headers = {
    "User-Agent": "WikimediaLogos/1.0 (https://example.com/contact)"
}

ORG_LIST_PATH = Path(__file__).with_name("orglist.txt")
OUTPUT_DIR = Path(__file__).with_name("output")

def fetch_logo_from_infobox(org_name):
    """Fetch logo from Wikipedia article's infobox - gets first image from infobox tbody. Returns list with single logo or empty list."""
    url = "https://en.wikipedia.org/w/api.php"
    
    # Search for the Wikipedia article
    search_params = {
        "action": "query",
        "format": "json",
        "list": "search",
        "srsearch": org_name,
        "srlimit": 1,
        "srnamespace": 0
    }
    
    try:
        search_response = requests.get(url, params=search_params, headers=headers, timeout=10)
        search_response.raise_for_status()
        search_data = search_response.json()
    except (requests.exceptions.RequestException, requests.exceptions.JSONDecodeError) as e:
        return []
    
    search_results = search_data.get("query", {}).get("search", [])
    if not search_results:
        return []
    
    article_title = search_results[0]["title"]
    
    # Get parsed HTML of the article
    parse_params = {
        "action": "parse",
        "format": "json",
        "page": article_title,
        "prop": "text"
    }
    
    try:
        parse_response = requests.get(url, params=parse_params, headers=headers, timeout=10)
        parse_response.raise_for_status()
        parse_data = parse_response.json()
    except (requests.exceptions.RequestException, requests.exceptions.JSONDecodeError):
        return []
    
    html_content = parse_data.get("parse", {}).get("text", {}).get("*", "")
    if not html_content:
        return []
    
    # Parse HTML to find infobox and first image in tbody
    soup = BeautifulSoup(html_content, "html.parser")
    infobox = soup.find("table", class_="infobox")
    
    if not infobox:
        return []
    
    tbody = infobox.find("tbody")
    if not tbody:
        return []
    
    # Find first img tag in tbody
    first_img = tbody.find("img")
    if not first_img:
        return []
    
    # Get image source - could be relative or absolute
    img_src = first_img.get("src", "")
    if not img_src:
        return []
    
    # Convert to full URL if relative
    if img_src.startswith("//"):
        img_src = "https:" + img_src
    elif img_src.startswith("/"):
        img_src = "https://en.wikipedia.org" + img_src
    
    # Extract filename from src to get the File: title
    # Wikipedia image URLs: /wikipedia/commons/thumb/a/ab/Logo.svg/220px-Logo.svg.png
    # Pattern: /commons/thumb/[char1]/[char1char2]/[filename]/[size]-[filename].[ext]
    # The actual filename is the part before the size prefix
    
    # Try to get filename from the img's parent link (more reliable)
    parent_link = first_img.find_parent("a")
    if parent_link and parent_link.get("href", "").startswith("/wiki/File:"):
        filename = parent_link.get("href").replace("/wiki/File:", "").replace("_", " ")
        image_title = f"File:{filename}"
    else:
        # Fallback: extract from URL path
        parts = img_src.split("/")
        filename = None
        for i, part in enumerate(parts):
            if part == "thumb" and i + 2 < len(parts):
                # Filename is 2 parts after "thumb": /thumb/[char]/[chars]/[filename]
                if i + 2 < len(parts):
                    potential_filename = parts[i + 2]
                    # Remove size prefix if present (e.g., "220px-Logo.svg.png" -> "Logo.svg")
                    if "px-" in potential_filename:
                        filename = potential_filename.split("px-", 1)[1]
                        # Remove thumbnail extension if present
                        if "." in filename:
                            base = filename.rsplit(".", 1)[0]
                            # Get original extension from earlier in path if available
                            if i + 1 < len(parts):
                                orig_part = parts[i + 1]
                                if "." in orig_part:
                                    ext = orig_part.rsplit(".", 1)[1]
                                    filename = f"{base}.{ext}"
                                else:
                                    filename = base
                            else:
                                filename = base
                    else:
                        filename = potential_filename
                    break
        
        if not filename:
            return []
        
        image_title = f"File:{filename}"
    
    # Get full URL and timestamp from imageinfo
    image_params = {
        "action": "query",
        "format": "json",
        "titles": image_title,
        "prop": "imageinfo",
        "iiprop": "url|timestamp",
        "iilimit": 1
    }
    
    try:
        img_response = requests.get(url, params=image_params, headers=headers, timeout=10)
        img_response.raise_for_status()
        img_data = img_response.json()
        img_pages = img_data.get("query", {}).get("pages", {})
        
        for img_page_id, img_page in img_pages.items():
            if "imageinfo" in img_page and img_page["imageinfo"]:
                info = img_page["imageinfo"][0]
                logo_url = info.get("url")
                timestamp = info.get("timestamp", "")
                
                if logo_url:
                    return [{
                        "url": logo_url,
                        "title": image_title,
                        "timestamp": timestamp
                    }]
    except (requests.exceptions.RequestException, requests.exceptions.JSONDecodeError):
        pass
    
    return []

def fetch_logos(org_name):
    """Fetch all matching logo files for an organization. Returns list of dicts with url, title, timestamp."""
    found_files = {}  # Use dict to avoid duplicates by title
    search_terms = [
        f'"{org_name} logo"',
        f'"Logo of {org_name}"',
        f'"{org_name} emblem"',
        f'"{org_name} wordmark"'
    ]

    for term in search_terms:
        url = "https://commons.wikimedia.org/w/api.php"
        params = {
            "action": "query",
            "format": "json",
            "list": "search",
            "srsearch": term,
            "srlimit": 10,  # Increased to get more results
            "srnamespace": 6,  # Namespace 6 = File: namespace (media files only)
            # Other namespaces: 0=Main, 1=Talk, 2=User, 3=User talk, 4=Project, 5=Project talk,
            # 6=File, 7=File talk, 8=MediaWiki, 9=MediaWiki talk, 10=Template, etc.
            # For logos, we only need namespace 6 (File:). Increasing to 7+ would search
            # non-file pages (like "File talk:" discussions) which don't contain images.
            "srwhat": "text"
        }

        try:
            response = requests.get(url, params=params, headers=headers, timeout=10)
            response.raise_for_status()
            data = response.json()
        except (requests.exceptions.RequestException, requests.exceptions.JSONDecodeError) as e:
            print(f"Error fetching search results for '{term}': {e}")
            continue

        results = data.get("query", {}).get("search", [])

        for r in results:
            title = r["title"]
            if not title.startswith("File:"):
                continue
            
            # Skip if we've already processed this file
            if title in found_files:
                continue

            # Fetch the actual image URL
            file_params = {
                "action": "query",
                "format": "json",
                "titles": title,
                "prop": "imageinfo",
                "iiprop": "url|timestamp",
                "iilimit": 1
            }

            try:
                image_response = requests.get(url, params=file_params, headers=headers, timeout=10)
                image_response.raise_for_status()
                image_data = image_response.json()
            except (requests.exceptions.RequestException, requests.exceptions.JSONDecodeError) as e:
                print(f"Error fetching image data for '{title}': {e}")
                continue

            pages = image_data.get("query", {}).get("pages", {})

            for page_id, page in pages.items():
                if "imageinfo" not in page:
                    continue
                info = page["imageinfo"][0]
                timestamp = info.get("timestamp")
                logo_url = info.get("url")
                if not (timestamp and logo_url):
                    continue
                
                found_files[title] = {
                    "url": logo_url,
                    "title": title,
                    "timestamp": timestamp
                }

    # Filter files: must be .svg or .png, and filename must contain org_name and "logo"
    filtered_files = []
    org_name_lower = org_name.lower()
    
    for file_info in found_files.values():
        title = file_info["title"]
        # Extract filename from "File:filename.ext"
        filename = title.replace("File:", "").lower()
        
        # Check file extension
        file_ext = Path(filename).suffix.lower()
        if file_ext not in [".svg", ".png"]:
            continue
        
        # Check if filename contains organization name and "logo"
        if org_name_lower not in filename or "logo" not in filename:
            continue
        
        filtered_files.append(file_info)
    
    # Return list sorted by timestamp (newest first) limited to latest five
    filtered_files.sort(key=lambda x: x["timestamp"], reverse=True)
    return filtered_files[:5]

def load_organizations(file_path: Path = ORG_LIST_PATH) -> list[str]:
    """Read organization names from a text file, ignoring blanks and comments."""
    try:
        with file_path.open(encoding="utf-8") as infile:
            return [
                line.strip()
                for line in infile
                if line.strip() and not line.lstrip().startswith("#")
            ]
    except FileNotFoundError:
        print(f"Organization list not found at {file_path}")
        return []


def download_logo(org_name: str, logo_url: str, file_title: str, output_dir: Path = OUTPUT_DIR, index: int = 0) -> Path | None:
    """Download the logo to the output directory, returning the saved path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    parsed = urlparse(logo_url)
    ext = Path(parsed.path).suffix or ".bin"
    safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in org_name)
    
    # Extract filename from File: title (e.g., "File:Adidas Logo.svg" -> "Adidas_Logo.svg")
    file_name = file_title.replace("File:", "").replace(" ", "_")
    safe_file_name = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in file_name)
    
    # If multiple files, add index to avoid overwriting
    base_name = Path(safe_file_name).stem
    if index > 0:
        destination = output_dir / f"{safe_name}_{index}_{base_name}{ext}"
    else:
        destination = output_dir / f"{safe_name}_{base_name}{ext}"

    try:
        response = requests.get(logo_url, headers=headers, timeout=30)
        response.raise_for_status()
        destination.write_bytes(response.content)
        return destination
    except (requests.exceptions.RequestException, OSError) as e:
        print(f"Failed to download {org_name} logo from {logo_url}: {e}")
        return None


if __name__ == "__main__":
    organizations = load_organizations()
    if not organizations:
        print("No organizations to process.")
    for org in organizations:
        combined_files: list[dict] = []
        seen_titles: set[str] = set()

        def add_files(files: list[dict]) -> None:
            for file_info in files:
                title = file_info.get("title")
                if title and title not in seen_titles:
                    seen_titles.add(title)
                    combined_files.append(file_info)

        # Try fetching from Wikipedia infobox first
        infobox_files = fetch_logo_from_infobox(org)
        if infobox_files:
            add_files(infobox_files)

        infobox_has_logo = any(
            "logo" in file_info.get("title", "").lower() for file_info in infobox_files
        )
        needs_fallback = not infobox_files or not infobox_has_logo

        source_parts = []
        if infobox_files:
            source_parts.append("Wikipedia infobox")

        fallback_files = []
        if needs_fallback:
            fallback_files = fetch_logos(org)
            if fallback_files:
                add_files(fallback_files)
                source_parts.append("Wikimedia Commons")

        # Sort all combined files by timestamp (newest first)
        if combined_files:
            combined_files.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
            source_label = " + ".join(source_parts) if source_parts else "Wikimedia Commons"
            print(f"\n{org}: Found {len(combined_files)} matching file(s) from {source_label}")
            for idx, file_info in enumerate(combined_files):
                # Parse and format the timestamp
                try:
                    ts = datetime.fromisoformat(file_info["timestamp"].replace("Z", "+00:00"))
                    date_str = ts.strftime("%Y-%m-%d")
                except (ValueError, KeyError, AttributeError):
                    date_str = file_info.get("timestamp", "")
                
                saved_path = download_logo(org, file_info["url"], file_info["title"], index=idx)
                if saved_path:
                    print(f"  [{idx+1}] {file_info['title']} ({date_str}) → {saved_path.name}")
                else:
                    print(f"  [{idx+1}] {file_info['title']} ({date_str}) → download failed")
        else:
            print(f"{org} → No matching files found")