"""GraphQL query text. Queries only, no mutations."""

RATE = "rateLimit { cost remaining resetAt }"
_ROLLUP = "commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }"

OPEN_PRS = (
    """query($after: String) {
  %s
  repository(owner: "apache", name: "airflow") {
    pullRequests(states: OPEN, first: 50, after: $after, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number createdAt updatedAt %s }
    }
  }
}"""
    % (RATE, _ROLLUP)
)

SEARCH_PRS = (
    """query($q: String!, $after: String) {
  %s
  search(query: $q, type: ISSUE, first: 50, after: $after) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest { number updatedAt %s } }
  }
}"""
    % (RATE, _ROLLUP)
)

_COMMIT = "oid committedDate statusCheckRollup { state }"

TIMELINE_TYPES = (
    "[ISSUE_COMMENT, PULL_REQUEST_REVIEW, CONVERT_TO_DRAFT_EVENT, READY_FOR_REVIEW_EVENT, "
    "CLOSED_EVENT, REOPENED_EVENT, MERGED_EVENT, LABELED_EVENT, UNLABELED_EVENT, "
    "RENAMED_TITLE_EVENT, MARKED_AS_DUPLICATE_EVENT, HEAD_REF_FORCE_PUSHED_EVENT]"
)

_WHO = "actor { login }"
TIMELINE_FIELDS = f"""
  pageInfo {{ hasNextPage endCursor }}
  nodes {{
    __typename
    ... on IssueComment {{ createdAt author {{ login __typename }} authorAssociation body }}
    ... on PullRequestReview {{ createdAt author {{ login __typename }} authorAssociation body state }}
    ... on ConvertToDraftEvent {{ createdAt {_WHO} }}
    ... on ReadyForReviewEvent {{ createdAt {_WHO} }}
    ... on ClosedEvent {{ createdAt {_WHO} }}
    ... on ReopenedEvent {{ createdAt {_WHO} }}
    ... on MergedEvent {{ createdAt {_WHO} }}
    ... on LabeledEvent {{ createdAt {_WHO} label {{ name }} }}
    ... on UnlabeledEvent {{ createdAt {_WHO} label {{ name }} }}
    ... on RenamedTitleEvent {{ createdAt {_WHO} previousTitle currentTitle }}
    ... on MarkedAsDuplicateEvent {{ createdAt {_WHO} }}
    ... on HeadRefForcePushedEvent {{
      createdAt {_WHO} beforeCommit {{ {_COMMIT} }} afterCommit {{ {_COMMIT} }}
    }}
  }}
"""

PR_FIELDS = f"""
  number title body state isDraft createdAt updatedAt closedAt mergedAt
  author {{ login __typename }} authorAssociation mergedBy {{ login }}
  headRefOid baseRefName changedFiles mergeable
  labels(first: 30) {{ nodes {{ name }} }}
  closingIssuesReferences(first: 10) {{ nodes {{ number }} }}
  files(first: 100) {{ nodes {{ path }} }}
  userContentEdits(first: 15) {{ nodes {{ editedAt editor {{ login }} diff }} }}
  commits(last: 40) {{ nodes {{ commit {{ {_COMMIT} }} }} }}
  timelineItems(first: 60, itemTypes: {TIMELINE_TYPES}) {{ {TIMELINE_FIELDS} }}
"""


def pr_batch(numbers: list[int]) -> str:
    parts = " ".join(f"p{n}: pullRequest(number: {int(n)}) {{ {PR_FIELDS} }}" for n in numbers)
    return f'query {{ {RATE} repository(owner: "apache", name: "airflow") {{ {parts} }} }}'


TIMELINE_PAGE = f"""query($number: Int!, $after: String) {{
  {RATE}
  repository(owner: "apache", name: "airflow") {{
    pullRequest(number: $number) {{
      timelineItems(first: 100, after: $after, itemTypes: {TIMELINE_TYPES}) {{ {TIMELINE_FIELDS} }}
    }}
  }}
}}"""

_CHECKS = """
  ... on Commit {
    checkSuites(first: 40) { nodes {
      checkRuns(first: 50, filterBy: {conclusions: [FAILURE, TIMED_OUT, STARTUP_FAILURE]}) {
        nodes { name conclusion completedAt }
      }
    } }
    status { contexts { context state createdAt } }
  }
"""


def check_batch(shas: list[str]) -> str:
    parts = []
    for index, sha in enumerate(shas):
        if not all(c in "0123456789abcdef" for c in sha):
            raise ValueError("not a commit sha")
        parts.append(f'c{index}: object(oid: "{sha}") {{ {_CHECKS} }}')
    return f'query {{ {RATE} repository(owner: "apache", name: "airflow") {{ {" ".join(parts)} }} }}'
