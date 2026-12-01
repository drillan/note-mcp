"""Deleting draft articles (DELETE /v1/notes/n/{key})."""

from __future__ import annotations

from note_mcp.api.client import NoteAPIClient
from note_mcp.api.listing import fetch_note_list
from note_mcp.api.note_ids import fetch_note_detail
from note_mcp.api.responses import raise_for_note_error
from note_mcp.models import (
    DELETE_ERROR_PUBLISHED_ARTICLE,
    ArticleStatus,
    ArticleSummary,
    BulkDeletePreview,
    BulkDeleteResult,
    DeletePreview,
    DeleteResult,
    ErrorCode,
    FailedArticle,
    NoteAPIError,
    Session,
)

# Pages read before the draft list is given up as unfinished (stops a list that
# never reports its last page). The number of drafts per page is not recorded.
DELETE_ALL_DRAFTS_MAX_PAGES: int = 100
# Number of articles to show in preview when confirm=False
DELETE_ALL_DRAFTS_PREVIEW_LIMIT: int = 10


async def delete_draft(
    session: Session,
    article_key: str,
    *,
    confirm: bool = False,
) -> DeleteResult | DeletePreview:
    """Delete a draft article.

    Deletes a draft article from note.com. Only draft articles can be deleted;
    published articles will raise an error.

    This function implements a two-step confirmation flow:
    1. When confirm=False: Returns a DeletePreview with article info
    2. When confirm=True: Actually deletes the article

    Args:
        session: Authenticated session
        article_key: Key of the article to delete (format: nXXXXXXXXXXXX)
        confirm: Confirmation flag (must be True to execute deletion)

    Returns:
        DeletePreview when confirm=False (shows what will be deleted)
        DeleteResult when confirm=True (deletion result)

    Raises:
        NoteAPIError: If article is published, not found, or API fails

    Example:
        # Step 1: Preview what will be deleted
        preview = await delete_draft(session, "n1234567890ab", confirm=False)
        print(f"Will delete: {preview.article_title}")

        # Step 2: Actually delete
        result = await delete_draft(session, "n1234567890ab", confirm=True)
        print(f"Deleted: {result.message}")
    """
    # Step 1: Fetch article info to validate and get details
    article = (await fetch_note_detail(session, article_key)).to_article()

    # Check if article is published (cannot delete published articles)
    if article.status == ArticleStatus.PUBLISHED:
        raise NoteAPIError(
            code=ErrorCode.API_ERROR,
            message=DELETE_ERROR_PUBLISHED_ARTICLE,
            details={"article_key": article_key, "status": article.status.value},
        )

    # A deleted article (Issue #209) is ARTICLE_NOT_FOUND in fetch_note_detail

    # If confirm=False, return preview without deleting
    if not confirm:
        return DeletePreview(
            article_id=article.id,
            article_key=article.key,
            article_title=article.title,
            status=article.status,
            message=f"下書き記事「{article.title}」を削除しますか？confirm=True を指定して再度呼び出してください。",
        )

    # Step 2: Execute deletion (confirm=True)
    # Note: The delete endpoint requires /n/ prefix before the article key
    async with NoteAPIClient(session) as client:
        await _delete_note(client, article_key)

    return DeleteResult(
        success=True,
        article_id=article.id,
        article_key=article.key,
        article_title=article.title,
        message=f"下書き記事「{article.title}」({article.key})を削除しました。",
    )


async def delete_all_drafts(
    session: Session,
    *,
    confirm: bool = False,
) -> BulkDeleteResult | BulkDeletePreview:
    """Delete all draft articles.

    Deletes all draft articles for the authenticated user.
    Implements a two-step confirmation flow for safety.

    This function:
    1. Fetches every page of the draft list, up to the page marked last
    2. When confirm=False: Returns a BulkDeletePreview listing all drafts
    3. When confirm=True: Sequentially deletes each draft

    Args:
        session: Authenticated session
        confirm: Confirmation flag (must be True to execute deletion)

    Returns:
        BulkDeletePreview when confirm=False (shows what will be deleted)
        BulkDeleteResult when confirm=True (deletion results with success/failure counts)

    Raises:
        NoteAPIError: If the draft list cannot be read to its last page (an
            empty page not marked last, or DELETE_ALL_DRAFTS_MAX_PAGES pages
            without the last one), in both modes and before anything is
            deleted, or if a list request fails. Also API_ERROR when deleting one
            draft fails with an exception other than NoteAPIError (a timeout, for
            example): the deletion stops there, and the message and details list the
            drafts deleted and failed so far, the interrupted draft (which may or may
            not be deleted) and the number not deleted; the original exception is
            the cause. A NoteAPIError for one draft is collected in failed_articles
            and the deletion goes on.

    Example:
        # Step 1: Preview what will be deleted
        preview = await delete_all_drafts(session, confirm=False)
        print(f"Will delete {preview.total_count} drafts")

        # Step 2: Actually delete all
        result = await delete_all_drafts(session, confirm=True)
        print(f"Deleted: {result.deleted_count}, Failed: {result.failed_count}")
    """
    # Step 1: Get all drafts, before anything is deleted
    async with NoteAPIClient(session) as client:
        article_summaries = await _list_all_drafts(client)

    total_count = len(article_summaries)

    # If no drafts, return early
    if total_count == 0:
        if not confirm:
            return BulkDeletePreview(
                total_count=0,
                articles=[],
                message="削除対象の下書きがありません。",
            )
        return BulkDeleteResult(
            success=True,
            total_count=0,
            deleted_count=0,
            failed_count=0,
            deleted_articles=[],
            failed_articles=[],
            message="削除対象の下書きがありません。",
        )

    # If confirm=False, return preview
    if not confirm:
        return BulkDeletePreview(
            total_count=total_count,
            articles=article_summaries[:DELETE_ALL_DRAFTS_PREVIEW_LIMIT],
            message=f"{total_count}件の下書き記事を削除しますか？confirm=True を指定して再度呼び出してください。",
        )

    # Step 2: Execute deletion (confirm=True)
    deleted_articles: list[ArticleSummary] = []
    failed_articles: list[FailedArticle] = []

    async with NoteAPIClient(session) as client:
        for summary in article_summaries:
            try:
                await _delete_note(client, summary.article_key)
                deleted_articles.append(summary)
            except NoteAPIError as e:
                failed_articles.append(
                    FailedArticle(
                        article_id=summary.article_id,
                        article_key=summary.article_key,
                        title=summary.title,
                        error=e.message,
                    )
                )
            except Exception as e:
                # Issue #374: whether this draft was deleted is unknown (e.g. a timeout
                # after the request was sent), and the next requests are likely to fail
                # the same way, so stop instead of collecting it and moving on.
                # CancelledError and KeyboardInterrupt are not caught: they must stay
                # cancellations, and nobody receives a report for them.
                raise _interrupted_error(e, summary, total_count, deleted_articles, failed_articles) from e

    deleted_count = len(deleted_articles)
    failed_count = len(failed_articles)
    success = failed_count == 0

    # Build result message
    if failed_count == 0:
        message = f"{deleted_count}件の下書き記事を削除しました。"
    else:
        message = (
            f"{total_count}件中{deleted_count}件の下書き記事を削除しました。{failed_count}件の削除に失敗しました。"
        )

    return BulkDeleteResult(
        success=success,
        total_count=total_count,
        deleted_count=deleted_count,
        failed_count=failed_count,
        deleted_articles=deleted_articles,
        failed_articles=failed_articles,
        message=message,
    )


def _interrupted_error(
    error: Exception,
    interrupted: ArticleSummary,
    total_count: int,
    deleted_articles: list[ArticleSummary],
    failed_articles: list[FailedArticle],
) -> NoteAPIError:
    """Build the error that reports a bulk deletion stopped by a failure other than NoteAPIError.

    The tool shows only the message, so it lists what was deleted and what failed
    before the interruption; details carry the same for the log and library callers.
    """
    cause_type = type(error).__name__
    remaining_count = total_count - len(deleted_articles) - len(failed_articles) - 1
    lines = [
        f"{cause_type}: {error}。下書き{total_count}件のうち「{interrupted.title}」({interrupted.article_key})"
        "の削除中に失敗したため中断しました。この下書きは削除されたか分かりません。"
        + (f"{remaining_count}件は削除していません。" if remaining_count > 0 else "")
    ]
    if deleted_articles:
        lines += ["", "削除成功:"]
        lines += [f"  - {article.title} (キー: {article.article_key})" for article in deleted_articles]
    if failed_articles:
        lines += ["", "削除失敗:"]
        lines += [f"  - {failed.title}: {failed.error}" for failed in failed_articles]
    return NoteAPIError(
        code=ErrorCode.API_ERROR,
        message="\n".join(lines),
        details={
            "cause_type": cause_type,
            "total_count": total_count,
            "interrupted_article_key": interrupted.article_key,
            "deleted_article_keys": [article.article_key for article in deleted_articles],
            "failed_articles": [
                {"article_key": failed.article_key, "title": failed.title, "error": failed.error}
                for failed in failed_articles
            ],
            "remaining_count": remaining_count,
        },
    )


async def _list_all_drafts(client: NoteAPIClient) -> list[ArticleSummary]:
    """Read the draft list page by page until the page marked last (Issue #307).

    Raises:
        NoteAPIError: If a page is empty but not marked last, or the last page
            is not reached within DELETE_ALL_DRAFTS_MAX_PAGES pages
    """
    summaries: list[ArticleSummary] = []
    for page in range(1, DELETE_ALL_DRAFTS_MAX_PAGES + 1):
        # FR-010: an item without id or key stops everything instead of being skipped
        data = await fetch_note_list(client, {"publish_status": "draft", "page": page})
        summaries.extend(
            ArticleSummary(
                article_id=str(note.id),
                article_key=note.key,
                # title is display-only, empty string is valid
                title=note.name or "",
            )
            for note in data.notes
        )
        if data.is_last_page:
            return summaries
        if not data.notes:
            raise NoteAPIError(
                code=ErrorCode.API_ERROR,
                message=(
                    f"下書きの一覧の{page}ページ目が空なのに最後のページではないため、"
                    "すべての下書きを対象にできません。削除は行っていません。"
                ),
                details={"page": page, "listed_count": len(summaries)},
            )
    raise NoteAPIError(
        code=ErrorCode.API_ERROR,
        message=(
            f"下書きの一覧が{DELETE_ALL_DRAFTS_MAX_PAGES}ページを超えたため、すべての下書きを対象にできません。"
            "削除は行っていません。note_delete_draft で個別に削除してください。"
        ),
        details={"max_pages": DELETE_ALL_DRAFTS_MAX_PAGES, "listed_count": len(summaries)},
    )


async def _delete_note(client: NoteAPIClient, article_key: str) -> None:
    """Delete an article. The only caller of the endpoint (FR-015).

    The delete endpoint needs "/n/" before the key. The success body is not
    read; only a note.com error wrapper is checked.

    Raises:
        NoteAPIError: If the request fails or note.com returns an error
    """
    response = await client.delete(f"/v1/notes/n/{article_key}")
    raise_for_note_error(response, "下書きの削除")
