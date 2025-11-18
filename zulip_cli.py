#!/usr/bin/env python3
"""
Zulip CLI - AI-optimized interface for searching Lean Zulip chat

Design principles:
- More context by default (surrounding messages)
- Auto-extract links and useful metadata
- Simple, clear commands with examples
- JSON-first for AI agents
"""

import click
import zulip
import json
import re
from urllib.parse import quote
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict
from requests.adapters import HTTPAdapter

# Default timeout increased from 15s to 60s for complex searches
DEFAULT_TIMEOUT = 60.0

class TimeoutHTTPAdapter(HTTPAdapter):
    """HTTP Adapter with configurable timeout"""
    def __init__(self, timeout, *args, **kwargs):
        self.timeout = timeout
        super().__init__(*args, **kwargs)

    def send(self, request, **kwargs):
        kwargs['timeout'] = self.timeout
        return super().send(request, **kwargs)

def get_client(timeout=DEFAULT_TIMEOUT):
    """Get Zulip client with configurable timeout"""
    client = zulip.Client(config_file="zuliprc")
    # Replace the session's adapters with timeout-enabled ones
    adapter = TimeoutHTTPAdapter(timeout=timeout)
    client.session.mount('http://', adapter)
    client.session.mount('https://', adapter)
    return client

SITE_URL = "https://leanprover.zulipchat.com"

# ============================================================================
# Helper Functions
# ============================================================================

def strip_html(html_text):
    """Remove HTML tags from text"""
    return re.sub('<.*?>', '', html_text)

def html_to_markdown(html_text):
    """Convert HTML to markdown (basic conversion)"""
    text = html_text
    # Code blocks
    text = re.sub(r'<pre><code>(.*?)</code></pre>', r'```\n\1\n```', text, flags=re.DOTALL)
    # Inline code
    text = re.sub(r'<code>(.*?)</code>', r'`\1`', text)
    # Links
    text = re.sub(r'<a[^>]*href="([^"]*)"[^>]*>(.*?)</a>', r'[\2](\1)', text)
    # Bold
    text = re.sub(r'<strong>(.*?)</strong>', r'**\1**', text)
    text = re.sub(r'<b>(.*?)</b>', r'**\1**', text)
    # Italic
    text = re.sub(r'<em>(.*?)</em>', r'*\1*', text)
    text = re.sub(r'<i>(.*?)</i>', r'*\1*', text)
    # Paragraphs
    text = re.sub(r'<p>(.*?)</p>', r'\1\n\n', text, flags=re.DOTALL)
    # Lists
    text = re.sub(r'<li>(.*?)</li>', r'- \1', text)
    text = re.sub(r'<ul>(.*?)</ul>', r'\1', text, flags=re.DOTALL)
    text = re.sub(r'<ol>(.*?)</ol>', r'\1', text, flags=re.DOTALL)
    # Headers
    text = re.sub(r'<h1>(.*?)</h1>', r'# \1\n', text)
    text = re.sub(r'<h2>(.*?)</h2>', r'## \1\n', text)
    text = re.sub(r'<h3>(.*?)</h3>', r'### \1\n', text)
    # Remove remaining tags
    text = re.sub(r'<[^>]+>', '', text)
    # Clean up extra whitespace
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()

def parse_relative_date(date_str):
    """Parse relative dates like '7d', '2w', '3m' or absolute dates"""
    if not date_str:
        return None

    # Try absolute date first
    for fmt in ['%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%Y/%m/%d']:
        try:
            return int(datetime.strptime(date_str, fmt).timestamp())
        except ValueError:
            continue

    # Try relative dates
    match = re.match(r'(\d+)([dwmy])', date_str.lower())
    if match:
        amount, unit = int(match.group(1)), match.group(2)
        now = datetime.now()
        if unit == 'd':
            delta = timedelta(days=amount)
        elif unit == 'w':
            delta = timedelta(weeks=amount)
        elif unit == 'm':
            delta = timedelta(days=amount * 30)
        elif unit == 'y':
            delta = timedelta(days=amount * 365)
        return int((now - delta).timestamp())

    # Try common phrases
    date_str_lower = date_str.lower()
    now = datetime.now()
    if date_str_lower in ['today', 'now']:
        return int(now.timestamp())
    elif date_str_lower == 'yesterday':
        return int((now - timedelta(days=1)).timestamp())
    elif date_str_lower == 'last week':
        return int((now - timedelta(weeks=1)).timestamp())
    elif date_str_lower == 'last month':
        return int((now - timedelta(days=30)).timestamp())

    raise ValueError(f"Could not parse date: {date_str}")

def extract_github_links(text):
    """Extract GitHub URLs from text"""
    github_pattern = r'https?://github\.com/[^\s<>"\')]+(?:/[^\s<>"\')]*)?'
    links = re.findall(github_pattern, text)
    return list(set(links))

def construct_message_url(site, stream_id, stream_name, topic, message_id):
    """Construct a Zulip message URL"""
    encoded_stream_name = stream_name.replace(' ', '-')
    encoded_topic = quote(topic)
    return f"{site}/#narrow/stream/{stream_id}-{encoded_stream_name}/topic/{encoded_topic}/near/{message_id}"

def get_message_context(client, message_id, context_size=3):
    """Get a message with surrounding context"""
    # First, get the specific message to find its stream and topic
    result = client.get_messages({
        "anchor": message_id,
        "num_before": 0,
        "num_after": 1,
        "narrow": []
    })

    if result["result"] != "success" or not result["messages"]:
        return None

    target_msg = result["messages"][0]
    stream = target_msg.get('display_recipient')
    topic = target_msg.get('subject')

    # Now get the context
    result = client.get_messages({
        "anchor": message_id,
        "num_before": context_size,
        "num_after": context_size,
        "narrow": [
            {"operator": "stream", "operand": stream},
            {"operator": "topic", "operand": topic}
        ]
    })

    if result["result"] != "success":
        return None

    return {
        'target_id': message_id,
        'stream': stream,
        'topic': topic,
        'messages': result["messages"]
    }

def format_message_rich(msg, is_target=False):
    """Format a message with all useful metadata"""
    content = strip_html(msg.get('match_content', msg['content']))
    url = construct_message_url(
        SITE_URL,
        msg['stream_id'],
        msg['display_recipient'],
        msg['subject'],
        msg['id']
    )

    # Extract GitHub links from content
    github_links = extract_github_links(msg.get('content_html', msg['content']))

    return {
        'id': msg['id'],
        'sender': msg['sender_full_name'],
        'sender_email': msg['sender_email'],
        'stream': msg.get('display_recipient'),
        'topic': msg.get('subject'),
        'date': datetime.fromtimestamp(msg['timestamp']).isoformat(),
        'timestamp': msg['timestamp'],
        'content': content,
        'content_html': msg['content'],
        'url': url,
        'github_links': github_links,
        'is_target': is_target
    }

# ============================================================================
# CLI Commands
# ============================================================================

@click.group()
def cli():
    """Zulip CLI - Search and retrieve messages from Lean Zulip chat"""
    pass

@cli.command()
@click.argument('query')
@click.option('--streams', help='Filter by streams (comma-separated). Example: "announce,mathlib4"')
@click.option('--since', help='Only messages since this date. Examples: "2025-09-01", "3m", "7d"')
@click.option('--until', help='Only messages before this date. Example: "2025-10-01"')
@click.option('--sender', help='Filter by sender name or email')
@click.option('--limit', default=10, help='Max results to return (default: 10)')
@click.option('--context', default=2, help='Number of surrounding messages to include (default: 2)')
@click.option('--format', type=click.Choice(['json', 'text', 'markdown']), default='json',
              help='Output format (default: json)')
@click.option('--no-context', is_flag=True, help='Disable surrounding message context')
@click.option('--timeout', default=DEFAULT_TIMEOUT, type=float,
              help=f'HTTP timeout in seconds (default: {DEFAULT_TIMEOUT}s)')
def search(query, streams, since, until, sender, limit, context, format, no_context, timeout):
    """
    Search for messages in Zulip chat.

    By default, includes surrounding messages for context and extracts GitHub links.

    EXAMPLE:
        # Search recent discussions about polynomials across multiple streams
        zulip_cli.py search "computable polynomial" --streams "announce,mathlib4" --since 3m
    """

    # Create client with configured timeout
    client = get_client(timeout=timeout)

    # Build narrow conditions
    narrow = [{"operator": "search", "operand": query}]

    if sender:
        narrow.append({"operator": "sender", "operand": sender})

    # Parse date filters
    since_ts = parse_relative_date(since) if since else None
    until_ts = parse_relative_date(until) if until else None

    # Execute search (potentially multiple times for multi-stream)
    all_messages = []

    if streams:
        stream_list = [s.strip() for s in streams.split(',')]
        for stream_name in stream_list:
            stream_narrow = narrow + [{"operator": "stream", "operand": stream_name}]
            request = {
                "anchor": "newest",
                "num_before": limit * 2,  # Get more than needed for filtering
                "num_after": 0,
                "narrow": stream_narrow,
            }
            result = client.get_messages(request)
            if result["result"] == "success":
                all_messages.extend(result["messages"])

        # Sort by timestamp and limit
        all_messages.sort(key=lambda m: m['timestamp'], reverse=True)
    else:
        request = {
            "anchor": "newest",
            "num_before": limit * 2,
            "num_after": 0,
            "narrow": narrow,
        }
        result = client.get_messages(request)

        if result["result"] != "success":
            click.echo(json.dumps({"error": result.get('msg', 'Unknown error')}), err=True)
            return

        all_messages = result["messages"]

    # Apply date filtering
    if since_ts:
        all_messages = [m for m in all_messages if m['timestamp'] >= since_ts]
    if until_ts:
        all_messages = [m for m in all_messages if m['timestamp'] <= until_ts]

    # Limit results
    all_messages = all_messages[:limit]

    # Get context for each message if requested
    if not no_context and context > 0:
        results_with_context = []
        for msg in all_messages:
            ctx = get_message_context(client, msg['id'], context)
            if ctx:
                # Format all messages in context
                formatted_messages = []
                for m in ctx['messages']:
                    formatted_messages.append(format_message_rich(m, is_target=(m['id'] == msg['id'])))

                results_with_context.append({
                    'stream': ctx['stream'],
                    'topic': ctx['topic'],
                    'target_message_id': ctx['target_id'],
                    'context': formatted_messages
                })

        output = {
            'query': query,
            'total_results': len(results_with_context),
            'results': results_with_context
        }
    else:
        # No context, just return messages
        formatted = [format_message_rich(m) for m in all_messages]
        output = {
            'query': query,
            'total_results': len(formatted),
            'results': formatted
        }

    # Output
    if format == 'json':
        click.echo(json.dumps(output, indent=2))
    elif format == 'markdown':
        click.echo(f"# Search Results: {query}\n")
        click.echo(f"Found {output['total_results']} results\n")

        for result in output['results']:
            if 'context' in result:
                click.echo(f"\n## #{result['stream']} > {result['topic']}\n")
                for msg in result['context']:
                    marker = "**[TARGET]**" if msg['is_target'] else ""
                    click.echo(f"{marker} **{msg['sender']}** ({msg['date']})")
                    click.echo(f"{msg['content'][:200]}...")
                    if msg['github_links']:
                        click.echo(f"GitHub: {', '.join(msg['github_links'])}")
                    click.echo(f"[Link]({msg['url']})\n")
            else:
                msg = result
                click.echo(f"\n**{msg['sender']}** in #{msg['stream']} > {msg['topic']}")
                click.echo(f"{msg['content'][:200]}...")
                if msg['github_links']:
                    click.echo(f"GitHub: {', '.join(msg['github_links'])}")
                click.echo(f"[Link]({msg['url']})\n")
    else:  # text
        click.echo(f"Search: {query}")
        click.echo(f"Found {output['total_results']} results\n")
        click.echo("=" * 80)

        for result in output['results']:
            if 'context' in result:
                click.echo(f"\n#{result['stream']} > {result['topic']}")
                click.echo("-" * 80)
                for msg in result['context']:
                    marker = ">>> " if msg['is_target'] else "    "
                    click.echo(f"{marker}[{msg['sender']}] {msg['date']}")
                    click.echo(f"{marker}{msg['content'][:150]}...")
                    if msg['github_links']:
                        click.echo(f"{marker}GitHub: {msg['github_links'][0]}")
                click.echo()
            else:
                msg = result
                click.echo(f"\n[{msg['sender']}] #{msg['stream']} > {msg['topic']}")
                click.echo(f"{msg['content'][:200]}...")
                click.echo(f"{msg['url']}\n")

@cli.command()
@click.argument('what', type=click.Choice(['thread', 'streams', 'topics']))
@click.argument('identifier', required=False)
@click.option('--stream', help='Stream name (for topics)')
@click.option('--since', help='Filter by date (for topics)')
@click.option('--limit', default=20, help='Max results')
@click.option('--format', type=click.Choice(['json', 'text', 'markdown']), default='json')
@click.option('--output', type=click.Path(), help='Export to file')
@click.option('--timeout', default=DEFAULT_TIMEOUT, type=float,
              help=f'HTTP timeout in seconds (default: {DEFAULT_TIMEOUT}s)')
def get(what, identifier, stream, since, limit, format, output, timeout):
    """
    Get specific information from Zulip.

    EXAMPLES:
        # Get full thread/topic
        zulip_cli.py get thread "Computable MvPolynomial" --stream announce

        # List all streams
        zulip_cli.py get streams

        # List active topics in a stream
        zulip_cli.py get topics mathlib4 --since 30d
    """

    # Create client with configured timeout
    client = get_client(timeout=timeout)

    if what == 'streams':
        result = client.get_streams()
        if result["result"] != "success":
            click.echo(json.dumps({"error": result.get('msg')}), err=True)
            return

        streams_list = result["streams"]

        if format == 'json':
            click.echo(json.dumps(streams_list, indent=2))
        else:
            click.echo("Available streams:\n")
            for s in sorted(streams_list, key=lambda x: x['name']):
                click.echo(f"  #{s['name']}")

    elif what == 'thread':
        if not identifier or not stream:
            click.echo("Error: 'get thread' requires TOPIC_NAME and --stream", err=True)
            return

        narrow = [
            {"operator": "stream", "operand": stream},
            {"operator": "topic", "operand": identifier}
        ]

        result = client.get_messages({
            "anchor": "newest",
            "num_before": limit,
            "num_after": 0,
            "narrow": narrow,
        })

        if result["result"] != "success":
            click.echo(json.dumps({"error": result.get('msg')}), err=True)
            return

        messages = result["messages"]
        formatted = [format_message_rich(m) for m in messages]

        output_data = {
            'stream': stream,
            'topic': identifier,
            'message_count': len(formatted),
            'messages': formatted
        }

        content = json.dumps(output_data, indent=2) if format == 'json' else str(output_data)

        if output:
            Path(output).write_text(content)
            click.echo(f"Exported {len(messages)} messages to {output}")
        else:
            click.echo(content)

    elif what == 'topics':
        target_stream = identifier or stream
        if not target_stream:
            click.echo("Error: 'get topics' requires STREAM_NAME", err=True)
            return

        narrow = [{"operator": "stream", "operand": target_stream}]
        since_ts = parse_relative_date(since) if since else None

        result = client.get_messages({
            "anchor": "newest",
            "num_before": limit * 10,
            "num_after": 0,
            "narrow": narrow,
        })

        if result["result"] != "success":
            click.echo(json.dumps({"error": result.get('msg')}), err=True)
            return

        messages = result["messages"]

        if since_ts:
            messages = [m for m in messages if m['timestamp'] >= since_ts]

        # Count messages per topic
        topic_info = defaultdict(lambda: {'count': 0, 'latest': 0})

        for msg in messages:
            topic_name = msg.get('subject')
            if topic_name:
                topic_info[topic_name]['count'] += 1
                topic_info[topic_name]['latest'] = max(
                    topic_info[topic_name]['latest'],
                    msg['timestamp']
                )

        # Sort by latest
        sorted_topics = sorted(
            topic_info.items(),
            key=lambda x: x[1]['latest'],
            reverse=True
        )[:limit]

        topics_list = [
            {
                'topic': name,
                'message_count': info['count'],
                'latest_date': datetime.fromtimestamp(info['latest']).isoformat()
            }
            for name, info in sorted_topics
        ]

        if format == 'json':
            click.echo(json.dumps({'stream': target_stream, 'topics': topics_list}, indent=2))
        else:
            click.echo(f"\nActive topics in #{target_stream}:\n")
            for t in topics_list:
                click.echo(f"  {t['topic']}")
                click.echo(f"    {t['message_count']} messages | Latest: {t['latest_date']}\n")

if __name__ == '__main__':
    cli()
