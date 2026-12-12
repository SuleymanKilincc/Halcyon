"""
Custom tools for Halcyon AI Agent.
Implements terminal access, file system operations, web capabilities,
web automation, file downloading, and archive extraction.
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Optional, List
import requests
from bs4 import BeautifulSoup
from langchain.tools import tool
import zipfile
import tarfile
import py7zr
import shutil
from urllib.parse import urlparse, unquote

import config

# ============================================================================
# TERMINAL TOOLS
# ============================================================================

def get_user_approval(operation: str, details: str) -> bool:
    """
    Request user approval for critical operations.
    Uses GUI callback if available, otherwise falls back to terminal input.
    
    Args:
        operation: Name of the operation
        details: Details about what will be executed
        
    Returns:
        True if approved, False otherwise
    """
    # Try to use GUI callback first
    approval_callback = config.get_approval_callback()
    
    if approval_callback is not None:
        try:
            return approval_callback(operation, details)
        except Exception as e:
            print(f"GUI approval error: {e}")
            # Fall through to terminal approval
    
    # Fallback to terminal input (for CLI mode)
    print(f"\n{config.COLORS['warning']}⚠️  APPROVAL REQUIRED{config.COLORS['reset']}")
    print(f"Operation: {operation}")
    print(f"Details: {details}")
    
    while True:
        response = input(f"\nApprove this operation? (Y/N): ").strip().upper()
        if response in ['Y', 'YES']:
            return True
        elif response in ['N', 'NO']:
            return False
        else:
            print("Please enter Y or N")

def is_dangerous_command(command: str) -> bool:
    """
    Check if a command contains dangerous keywords.
    
    Args:
        command: Command to check
        
    Returns:
        True if command is potentially dangerous
    """
    command_lower = command.lower()
    return any(keyword.lower() in command_lower 
               for keyword in config.DANGEROUS_COMMAND_KEYWORDS)

@tool
def execute_terminal_command(command: str) -> str:
    """
    Execute a terminal command on the local system.
    
    This tool allows running shell commands. All commands require user approval
    for safety. Use this when you need to:
    - Run system commands
    - Install packages
    - Check system information
    - Execute scripts
    
    Args:
        command: The shell command to execute
        
    Returns:
        Command output or error message
        
    Example:
        execute_terminal_command("ls -la")
        execute_terminal_command("python --version")
    """
    # Refused before asking: see core/commands.py. Not a security boundary; the question is.
    from core import commands

    # The question shows the command exactly as it will run, where, and for how long.
    folder = config.WORKSPACE_DIR
    details = commands.details_of(command, folder)
    reason = commands.refusal(command)
    if reason:
        # The window still shows it, without buttons, and records why (found in review).
        report = getattr(config.get_approval_callback(), "report_refusal", None)
        if report is not None:
            try:
                report("Run Command", details, reason)
            except Exception:  # noqa: BLE001 - reporting it must not run it
                pass
        return f"❌ Not run, and not asked: {reason}."
    if not get_user_approval("Run Command", details):
        # Said plainly: measured, after a declined "git --version" the 9B model answered "Git is not
        # currently installed", as if the command had run.
        return ("❌ Operation cancelled by user: the command did not run, so nothing is known about "
                "what it would have shown.")

    # The window's stop button ends the command and everything it started (config.set_cancel_check).
    cancelled = config.get_cancel_check()
    if cancelled is not None and cancelled():
        return "❌ The command was stopped by the user before it started."   # nothing is made either
    folder.mkdir(parents=True, exist_ok=True)
    return commands.run(command, folder, cancelled=cancelled)

# ============================================================================
# FILE SYSTEM TOOLS
# ============================================================================

@tool
def read_file(file_path: str, start_line: int = 0, end_line: int = 0) -> str:
    """
    Read a file: text, code, a log, a PDF or a Word document. A long file comes back one part at a time with line numbers, a log from its end; pass start_line to read another part (1 is the start, -50 the last 50 lines). To find something in a long file, use search_files instead of reading all of it.

    Args:
        file_path: Path to the file (absolute, or relative to the workspace)
        start_line: First line to show; negative counts from the end; 0 (default) is the start, or the end of a log
        end_line: Last line to show; 0 shows as much as fits

    Returns:
        The lines with their numbers, or a message saying what is wrong
    """
    from core import files

    try:
        path, note = files.resolve(file_path, config.get_workspace_path(), want="file")
        if path is None:
            return f"❌ {note}"
        text = files.read_window(path, int(start_line or 0), int(end_line or 0))
        return f"{note}\n{text}" if note else text
    except Exception as e:
        return f"❌ Error reading file: {str(e)}"

@tool
def write_file(file_path: str, content: str) -> str:
    """
    Write content to a file. Creates the file if it doesn't exist.
    
    Use this tool to create or overwrite files. Requires user approval.
    
    Args:
        file_path: Path to the file (relative to workspace or absolute)
        content: Content to write to the file
        
    Returns:
        Success message or error
        
    Example:
        write_file("hello.txt", "Hello, World!")
        write_file("script.py", "print('Hello')")
    """
    try:
        path = Path(file_path)
        
        # Convert to absolute path if relative
        if not path.is_absolute():
            path = config.get_workspace_path(file_path)
        # The question names the file that will really be opened: a link anywhere in the path is
        # followed now, so the card and the write cannot point at different files (found in review).
        path = path.resolve()
        
        # Check if sensitive file
        # ".BAT" is as much a script as ".bat" on Windows (found in review)
        if path.suffix.lower() in config.SENSITIVE_EXTENSIONS:
            if not get_user_approval(
                "Write Sensitive File", 
                f"Path: {path}\nExtension: {path.suffix}"
            ):
                return "❌ Operation cancelled by user"
        
        # Check if file exists (overwrite warning)
        operation = "Overwrite File" if path.exists() else "Create File"
        if not get_user_approval(operation, f"Path: {path}\nSize: {len(content.encode('utf-8'))} bytes"):
            return "❌ Operation cancelled by user"
        
        # Create parent directories if needed
        path.parent.mkdir(parents=True, exist_ok=True)
        
        # Write file
        # A yes to creating a file is not a yes to replacing one that appeared while the question
        # waited: "x" fails instead of overwriting it (found in review).
        try:
            with open(path, 'x' if operation == "Create File" else 'w', encoding='utf-8') as f:
                f.write(content)
        except FileExistsError:
            return f"❌ Not written: {path} was created by something else while waiting for the answer"
        
        return f"✓ File written successfully: {path}"
        
    except Exception as e:
        return f"❌ Error writing file: {str(e)}"

@tool
def append_to_file(file_path: str, content: str) -> str:
    """
    Append content to the end of a file. Creates the file if it doesn't exist.
    
    Use this tool to add content without overwriting existing data.
    
    Args:
        file_path: Path to the file (relative to workspace or absolute)
        content: Content to append
        
    Returns:
        Success message or error
        
    Example:
        append_to_file("log.txt", "New log entry\\n")
    """
    try:
        path = Path(file_path)
        
        # Convert to absolute path if relative
        if not path.is_absolute():
            path = config.get_workspace_path(file_path)
        # The question names the file that will really be opened: a link anywhere in the path is
        # followed now, so the card and the write cannot point at different files (found in review).
        path = path.resolve()
        
        # Request approval
        if not get_user_approval(
            "Append to Sensitive File" if path.suffix.lower() in config.SENSITIVE_EXTENSIONS else "Append to File",
            f"Path: {path}\nSize: {len(content.encode('utf-8'))} bytes"
        ):
            return "❌ Operation cancelled by user"
        
        # Create parent directories if needed
        path.parent.mkdir(parents=True, exist_ok=True)
        
        # Append to file
        with open(path, 'a', encoding='utf-8') as f:
            f.write(content)
        
        return f"✓ Content appended successfully: {path}"
        
    except Exception as e:
        return f"❌ Error appending to file: {str(e)}"

@tool
def list_directory(directory_path: str = ".", depth: int = 1) -> str:
    """
    List what is inside a folder, with file sizes. depth=2 or 3 also shows what is inside the subfolders, the quickest way to see how a whole project is laid out.

    Args:
        directory_path: Path to the folder (absolute, or relative to the workspace)
        depth: How many levels to show, 1 to 4

    Returns:
        The folder's contents, folders first
    """
    from core import files

    try:
        path, note = files.resolve(directory_path, config.get_workspace_path(), want="dir")
        if path is None:
            return f"❌ {note}"
        text = files.listing(path, int(depth or 1))
        return f"{note}\n{text}" if note else text
    except Exception as e:
        return f"❌ Error listing directory: {str(e)}"


@tool
def search_files(text: str, path: str) -> str:
    """
    Find the lines that contain some text in a file, or in every file under a folder (PDF and Word files too; case does not matter). Use it to find where something is defined or mentioned, or the errors in a log, instead of opening files one by one. To understand or debug a file, read it instead.

    Args:
        text: The word, name or phrase to look for
        path: A file or a folder (absolute, or relative to the workspace)

    Returns:
        Matching lines as file:line: text, or the closest lines when nothing matches exactly
    """
    from core import files

    try:
        target, note = files.resolve(path, config.get_workspace_path())
        if target is None:
            return f"❌ {note}"
        result = files.search(text, target)
        return f"{note}\n{result}" if note else result
    except Exception as e:
        return f"❌ Error searching: {str(e)}"

@tool
def delete_file(file_path: str) -> str:
    """
    Delete a file. Requires user approval for safety.
    
    Use this tool to remove files. Cannot delete directories.
    
    Args:
        file_path: Path to the file to delete
        
    Returns:
        Success message or error
        
    Example:
        delete_file("temp.txt")
    """
    try:
        path = Path(file_path)
        
        # Convert to absolute path if relative
        if not path.is_absolute():
            path = config.get_workspace_path(file_path)
        # Links in the folders are followed now, so the card names the real folder; the last part is
        # kept, because deleting a link removes the link, not what it points to (found in review).
        path = path.parent.resolve() / path.name
        
        # Check if file exists
        if not path.exists():
            return f"❌ File not found: {file_path}"
        
        if not path.is_file():
            return f"❌ Path is not a file (use with caution for directories): {file_path}"
        
        # Request approval
        if not get_user_approval("Delete File", f"Path: {path}"):
            return "❌ Operation cancelled by user"
        
        # Delete file
        path.unlink()
        
        return f"✓ File deleted successfully: {path}"
        
    except Exception as e:
        return f"❌ Error deleting file: {str(e)}"

# ============================================================================
# WEB TOOLS
# ============================================================================

@tool
def search_web(query: str) -> str:
    """
    Search the web. Returns titles, links and short snippets; snippets can be out of date, so open the most relevant link with fetch_webpage before you answer, and name the site you used.

    Args:
        query: Search query string

    Returns:
        Numbered results with title, link and snippet
    """
    from core.web import format_search_results

    try:
        results = _web_search(query)
    except Exception as e:
        return f"❌ Search error: {str(e)}"
    return format_search_results(query, results)


def _web_search(query: str) -> list:
    """
    Title, link and snippet of the top results (DuckDuckGo; no API key).

    The search sometimes comes back empty for a query that works a moment later, so the
    other backends are tried before saying there is nothing. (The LangChain wrapper used
    before needs a package that is not installed here, so search had been failing.)
    """
    import warnings

    try:
        from ddgs import DDGS
    except ImportError:
        from duckduckgo_search import DDGS
    last_error = None
    for backend in ("auto", "html", "lite"):
        # record=True: the package announces its own rename on every call and resets the
        # warning filters to do it, so ignoring is not enough; recording swallows it.
        with warnings.catch_warnings(record=True):
            try:
                results = DDGS().text(query, max_results=config.SEARCH_MAX_RESULTS, backend=backend)
            except Exception as error:  # noqa: BLE001 - try the next backend
                last_error = error
                continue
        if results:
            return list(results)
    if last_error is not None:
        raise last_error
    return []


@tool
def fetch_webpage(url: str, find: str = "") -> str:
    """
    Read a web page as text. Pass find='a word' to get only the parts of a long page that mention it, which is how to reach something far down a page.

    Args:
        url: URL of the webpage to fetch
        find: Optional word or phrase; only the parts of the page that mention it are returned

    Returns:
        The page's text (the start of it, or the parts that mention `find`)
    """
    from core.web import page_view

    try:
        if not url.startswith(('http://', 'https://')):
            return "❌ Invalid URL: must start with http:// or https://"
        response = requests.get(url, headers=config.REQUEST_HEADERS, timeout=config.REQUEST_TIMEOUT)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, 'lxml')
        for element in soup(['script', 'style', 'nav', 'footer', 'header']):
            element.decompose()
        text = soup.get_text(separator='\n', strip=True)
        return page_view(url, text, find or "")
    except requests.Timeout:
        return f"❌ Timeout: Could not fetch webpage within {config.REQUEST_TIMEOUT} seconds"
    except requests.RequestException as e:
        return f"❌ Error fetching webpage: {str(e)}"
    except Exception as e:
        return f"❌ Error parsing webpage: {str(e)}"

# ============================================================================
# WEB AUTOMATION TOOLS
# ============================================================================

@tool
def browse_website_interactive(url: str, actions: str = "") -> str:
    """
    Browse and interact with modern JavaScript-heavy websites using Playwright.
    
    Use this tool when regular web scraping fails due to JavaScript requirements.
    Can handle SPAs, dynamic content, and interactive elements.
    
    Args:
        url: URL of the website to browse
        actions: Optional actions to perform (e.g., "click button", "scroll down")
        
    Returns:
        Page content or action result
        
    Example:
        browse_website_interactive("https://example.com")
        browse_website_interactive("https://example.com", "click login button")
    """
    try:
        from playwright.sync_api import sync_playwright
        
        # Request approval for web automation
        if not get_user_approval(
            "Web Browser Automation",
            f"URL: {url}\nActions: {actions or 'Load and extract content'}\nNote: Will open headless browser"
        ):
            return "❌ Operation cancelled by user"
        
        with sync_playwright() as p:
            # Launch browser (headless mode)
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            
            # Navigate to URL
            page.goto(url, timeout=30000)
            
            # Wait for page to load
            page.wait_for_load_state("networkidle", timeout=10000)
            
            # Perform actions if specified
            if actions:
                # Simple action interpreter
                actions_lower = actions.lower()
                
                if "click" in actions_lower:
                    # Extract element to click
                    parts = actions_lower.split("click")
                    if len(parts) > 1:
                        selector = parts[1].strip()
                        page.click(f"text={selector}")
                        page.wait_for_load_state("networkidle")
                
                elif "scroll" in actions_lower:
                    if "down" in actions_lower:
                        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    elif "up" in actions_lower:
                        page.evaluate("window.scrollTo(0, 0)")
                
                elif "type" in actions_lower or "fill" in actions_lower:
                    # Extract selector and text
                    # Format: "type 'text' in selector"
                    pass  # Basic implementation
            
            # Get page content
            content = page.content()
            
            # Extract text from HTML
            soup = BeautifulSoup(content, 'lxml')
            for element in soup(['script', 'style', 'nav', 'footer', 'header']):
                element.decompose()
            
            text = soup.get_text(separator='\n', strip=True)
            lines = [line.strip() for line in text.split('\n') if line.strip()]
            clean_content = '\n'.join(lines)
            
            # Close browser
            browser.close()
            
            # Truncate if too long
            if len(clean_content) > config.MAX_OUTPUT_LENGTH:
                clean_content = clean_content[:config.MAX_OUTPUT_LENGTH] + "\n... (content truncated)"
            
            return f"✓ Browser automation completed\nURL: {url}\n\n{clean_content}"
            
    except ImportError:
        return "❌ Playwright not installed. Run: pip install playwright && playwright install chromium"
    except Exception as e:
        return f"❌ Browser automation error: {str(e)}"

# ============================================================================
# FILE DOWNLOAD TOOL
# ============================================================================

@tool
def download_file(url: str, filename: str = "") -> str:
    """
    Download a file from a URL and save it to the workspace.
    
    Use this tool to download files, documents, images, or archives from the internet.
    Files are automatically saved to the workspace directory.
    
    Args:
        url: URL of the file to download
        filename: Optional custom filename (auto-detected from URL if not provided)
        
    Returns:
        Success message with file path or error
        
    Example:
        download_file("https://example.com/document.pdf")
        download_file("https://example.com/image.jpg", "my_image.jpg")
    """
    try:
        # Validate URL
        if not url.startswith(('http://', 'https://')):
            return "❌ Invalid URL: must start with http:// or https://"
        
        # Auto-detect filename from URL if not provided
        if not filename:
            parsed_url = urlparse(url)
            filename = unquote(os.path.basename(parsed_url.path))
            
            # If still no filename, use timestamp
            if not filename or '.' not in filename:
                import time
                filename = f"download_{int(time.time())}"
        
        # Ensure filename is safe
        filename = os.path.basename(filename)  # Remove path components
        
        # Full path in workspace
        file_path = config.get_workspace_path(filename)
        
        # Request approval
        if not get_user_approval(
            "Download File",
            f"URL: {url}\nDestination: {file_path}\nNote: Will download file from internet"
        ):
            return "❌ Operation cancelled by user"
        
        # Download file
        print(f"Downloading: {url}")
        response = requests.get(
            url,
            headers=config.REQUEST_HEADERS,
            timeout=60,  # 1 minute timeout
            stream=True  # Stream for large files
        )
        response.raise_for_status()
        
        # Get file size
        total_size = int(response.headers.get('content-length', 0))
        size_mb = total_size / (1024 * 1024)
        
        # Check if file is too large (max 100MB)
        if total_size > 100 * 1024 * 1024:
            return f"❌ File too large: {size_mb:.1f}MB (max 100MB)"
        
        # Write file in chunks
        with open(file_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        
        # Get actual file size
        actual_size = os.path.getsize(file_path)
        actual_size_mb = actual_size / (1024 * 1024)
        
        return f"✓ File downloaded successfully\nURL: {url}\nSaved to: {file_path}\nSize: {actual_size_mb:.2f}MB"
        
    except requests.Timeout:
        return "❌ Download timeout: File took too long to download (60 seconds)"
    except requests.RequestException as e:
        return f"❌ Download error: {str(e)}"
    except Exception as e:
        return f"❌ Error downloading file: {str(e)}"

# ============================================================================
# ARCHIVE EXTRACTION TOOLS
# ============================================================================

@tool
def extract_archive(archive_path: str, extract_to: str = "") -> str:
    """
    Extract compressed archive files (.zip, .tar, .tar.gz, .7z) in the workspace.
    
    Use this tool to extract downloaded archives or compressed files.
    Supports ZIP, TAR, TAR.GZ, TGZ, and 7Z formats.
    
    Args:
        archive_path: Path to archive file (relative to workspace or absolute)
        extract_to: Optional destination directory (defaults to archive name)
        
    Returns:
        Success message with extracted files list or error
        
    Example:
        extract_archive("download.zip")
        extract_archive("archive.tar.gz", "extracted_files")
    """
    try:
        # Convert to absolute path if relative
        archive_path = Path(archive_path)
        if not archive_path.is_absolute():
            archive_path = config.get_workspace_path(str(archive_path))
        else:
            archive_path = Path(archive_path)
        
        # Check if file exists
        if not archive_path.exists():
            return f"❌ Archive not found: {archive_path}"
        
        if not archive_path.is_file():
            return f"❌ Path is not a file: {archive_path}"
        
        # Determine extraction directory
        if extract_to:
            extract_path = config.get_workspace_path(extract_to)
        else:
            # Use archive name without extension
            extract_path = config.get_workspace_path(archive_path.stem)
        
        # Request approval
        if not get_user_approval(
            "Extract Archive",
            f"Archive: {archive_path}\nExtract to: {extract_path}\nNote: Will extract all files"
        ):
            return "❌ Operation cancelled by user"
        
        # Create extraction directory
        extract_path.mkdir(parents=True, exist_ok=True)
        
        # Detect archive type and extract
        archive_ext = archive_path.suffix.lower()
        
        if archive_ext == '.zip':
            # Extract ZIP
            with zipfile.ZipFile(archive_path, 'r') as zip_ref:
                zip_ref.extractall(extract_path)
                file_list = zip_ref.namelist()
        
        elif archive_ext in ['.tar', '.gz', '.tgz', '.bz2']:
            # Extract TAR (including compressed variants)
            mode = 'r'
            if archive_ext == '.gz' or archive_path.suffixes[-2:] == ['.tar', '.gz']:
                mode = 'r:gz'
            elif archive_ext == '.bz2':
                mode = 'r:bz2'
            
            with tarfile.open(archive_path, mode) as tar_ref:
                tar_ref.extractall(extract_path)
                file_list = tar_ref.getnames()
        
        elif archive_ext == '.7z':
            # Extract 7Z
            with py7zr.SevenZipFile(archive_path, mode='r') as z:
                z.extractall(path=extract_path)
                file_list = z.getnames()
        
        else:
            return f"❌ Unsupported archive format: {archive_ext}\nSupported: .zip, .tar, .tar.gz, .tgz, .7z"
        
        # Count extracted files
        total_files = len(file_list)
        
        # List first 10 files
        preview = '\n'.join(f"  - {f}" for f in file_list[:10])
        if total_files > 10:
            preview += f"\n  ... and {total_files - 10} more files"
        
        return f"✓ Archive extracted successfully\nArchive: {archive_path.name}\nExtracted to: {extract_path}\nTotal files: {total_files}\n\nFiles:\n{preview}"
        
    except zipfile.BadZipFile:
        return f"❌ Corrupted or invalid ZIP file: {archive_path}"
    except tarfile.TarError as e:
        return f"❌ TAR extraction error: {str(e)}"
    except py7zr.Bad7zFile:
        return f"❌ Corrupted or invalid 7Z file: {archive_path}"
    except Exception as e:
        return f"❌ Error extracting archive: {str(e)}"

# ============================================================================
# HARDWARE MONITORING TOOLS (ASUS TUF)
# ============================================================================

@tool
def get_system_stats() -> str:
    """
    Get comprehensive system hardware statistics including CPU, GPU, RAM, and temperatures.
    
    Use this tool to monitor system performance and hardware health.
    Designed for ASUS TUF laptops but works on any Windows system.
    
    Returns:
        Formatted system statistics including:
        - CPU usage, temperature, frequency
        - GPU usage, temperature, memory
        - RAM usage
        - Disk usage
        - Battery status (if laptop)
        
    Example:
        get_system_stats()
    """
    try:
        import psutil
        import GPUtil
        
        output = []
        output.append("=" * 60)
        output.append("SYSTEM HARDWARE STATISTICS")
        output.append("=" * 60)
        
        # ====================================================================
        # CPU INFORMATION
        # ====================================================================
        output.append("\n📊 CPU INFORMATION:")
        output.append("-" * 60)
        
        cpu_percent = psutil.cpu_percent(interval=1, percpu=True)
        cpu_avg = sum(cpu_percent) / len(cpu_percent)
        output.append(f"  • Average Usage: {cpu_avg:.1f}%")
        output.append(f"  • Per Core Usage: {', '.join([f'{p:.1f}%' for p in cpu_percent[:8]])}")  # First 8 cores
        
        cpu_freq = psutil.cpu_freq()
        if cpu_freq:
            output.append(f"  • Current Frequency: {cpu_freq.current:.0f} MHz")
            output.append(f"  • Max Frequency: {cpu_freq.max:.0f} MHz")
        
        # CPU Temperature (Windows)
        try:
            import wmi
            w = wmi.WMI(namespace="root\\wmi")
            temperature_info = w.MSAcpi_ThermalZoneTemperature()
            if temperature_info:
                # Convert from tenths of Kelvin to Celsius
                temp_celsius = (temperature_info[0].CurrentTemperature / 10.0) - 273.15
                output.append(f"  • Temperature: {temp_celsius:.1f}°C")
        except:
            output.append(f"  • Temperature: Not available (WMI access required)")
        
        # ====================================================================
        # MEMORY INFORMATION
        # ====================================================================
        output.append("\n💾 MEMORY (RAM):")
        output.append("-" * 60)
        
        mem = psutil.virtual_memory()
        output.append(f"  • Total: {mem.total / (1024**3):.1f} GB")
        output.append(f"  • Used: {mem.used / (1024**3):.1f} GB ({mem.percent}%)")
        output.append(f"  • Available: {mem.available / (1024**3):.1f} GB")
        
        # ====================================================================
        # GPU INFORMATION
        # ====================================================================
        output.append("\n🎮 GPU INFORMATION:")
        output.append("-" * 60)
        
        try:
            gpus = GPUtil.getGPUs()
            if gpus:
                for i, gpu in enumerate(gpus):
                    output.append(f"  GPU {i}: {gpu.name}")
                    output.append(f"    • Load: {gpu.load * 100:.1f}%")
                    output.append(f"    • Memory Used: {gpu.memoryUsed:.0f} MB / {gpu.memoryTotal:.0f} MB ({gpu.memoryUtil * 100:.1f}%)")
                    output.append(f"    • Temperature: {gpu.temperature:.1f}°C")
                    output.append(f"    • Driver: {gpu.driver}")
            else:
                output.append("  • No NVIDIA GPU detected")
        except Exception as e:
            output.append(f"  • GPU stats unavailable: {str(e)}")
        
        # ====================================================================
        # DISK INFORMATION
        # ====================================================================
        output.append("\n💿 DISK USAGE:")
        output.append("-" * 60)
        
        partitions = psutil.disk_partitions()
        for partition in partitions[:3]:  # Show first 3 partitions
            try:
                usage = psutil.disk_usage(partition.mountpoint)
                output.append(f"  {partition.device}")
                output.append(f"    • Total: {usage.total / (1024**3):.1f} GB")
                output.append(f"    • Used: {usage.used / (1024**3):.1f} GB ({usage.percent}%)")
                output.append(f"    • Free: {usage.free / (1024**3):.1f} GB")
            except:
                pass
        
        # ====================================================================
        # BATTERY INFORMATION (Laptop)
        # ====================================================================
        if hasattr(psutil, "sensors_battery"):
            battery = psutil.sensors_battery()
            if battery:
                output.append("\n🔋 BATTERY:")
                output.append("-" * 60)
                output.append(f"  • Charge: {battery.percent}%")
                output.append(f"  • Plugged In: {'Yes' if battery.power_plugged else 'No'}")
                if not battery.power_plugged and battery.secsleft > 0:
                    hours = battery.secsleft // 3600
                    minutes = (battery.secsleft % 3600) // 60
                    output.append(f"  • Time Remaining: {hours}h {minutes}m")
        
        # ====================================================================
        # NETWORK INFORMATION
        # ====================================================================
        output.append("\n🌐 NETWORK:")
        output.append("-" * 60)
        
        net_io = psutil.net_io_counters()
        output.append(f"  • Bytes Sent: {net_io.bytes_sent / (1024**2):.1f} MB")
        output.append(f"  • Bytes Received: {net_io.bytes_recv / (1024**2):.1f} MB")
        
        output.append("\n" + "=" * 60)
        
        return "\n".join(output)
        
    except ImportError as e:
        return f"❌ Required library not installed: {str(e)}\nRun: pip install psutil GPUtil wmi"
    except Exception as e:
        return f"❌ Error getting system stats: {str(e)}"


# ============================================================================
# TOOL LIST
# ============================================================================

def get_all_tools() -> List:
    """
    Get list of all available tools.
    
    Returns:
        List of tool functions
    """
    return [
        # Terminal
        execute_terminal_command,
        
        # File System
        read_file,
        write_file,
        append_to_file,
        list_directory,
        search_files,
        delete_file,
        
        # Web
        search_web,
        fetch_webpage,
        
        # Advanced Web
        browse_website_interactive,
        
        # File Operations
        download_file,
        extract_archive,
        
        # Hardware Monitoring
        get_system_stats,
    ]
