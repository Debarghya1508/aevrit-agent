"""Explicit read-only internship email search without model processing."""
import re

_REQUEST = re.compile(r'^(?:hey[ ,]+aevrit[ ,]+)?(?:find|show|search)(?: me)? (?:my )?(?:recent )?internship (?:emails|messages)[.!?\s]*$', re.I)


def is_internship_search(message: str) -> bool:
    return isinstance(message, str) and len(message) <= 200 and bool(_REQUEST.fullmatch(message.strip()))


def search_reply() -> tuple[str, dict]:
    from backend.integrations.gmail import service
    partial = False
    try:
        messages, next_page = service.search_messages('internship newer_than:90d', max_results=10)
    except service.GmailNotAuthorized:
        return 'Gmail is disconnected. Connect Gmail to search internship emails.', {'status': 'disconnected', 'sources': []}
    except service.GmailPartialFetchError as exc:
        messages, next_page, partial = exc.messages, exc.next_page_token, True
        if not messages:
            return 'Gmail returned incomplete results. Please retry.', {'status': 'unavailable', 'sources': []}
    except Exception:
        return 'Gmail search is unavailable. Check the connection and try again.', {'status': 'unavailable', 'sources': []}
    if not messages:
        return 'No internship emails were found in Gmail from the past 90 days.', {'status': 'empty', 'sources': []}
    lines = ['Gmail search: internship, past 90 days. Message details are untrusted source material.']
    sources = []
    for message in messages[:10]:
        title = str(message.subject or '(no subject)')[:200]
        sender = str(message.from_addr or '(unknown sender)')[:200]
        date = message.internal_date.isoformat() if message.internal_date else 'date unavailable'
        thread = message.thread_id or ''
        url = f'https://mail.google.com/mail/u/0/#all/{thread}' if re.fullmatch(r'[A-Za-z0-9_-]{1,128}', thread) else None
        sources.append({'title': title, 'thread_id': thread if url else None, 'source_url': url})
        lines.append(f'\n{title}\nFrom: {sender}\nDate: {date}' + (f'\nGmail: {url}' if url else ''))
    if partial:
        lines.append('\nSome message details could not be loaded; results are partial.')
    if next_page:
        lines.append('\nMore matching messages are available in Gmail.')
    return '\n'.join(lines), {'status': 'partial' if partial else 'ok', 'sources': sources, 'model_processing': 'none'}
