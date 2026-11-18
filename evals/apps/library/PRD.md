# ShelfLife Product Requirements

## Purpose

ShelfLife is a tiny fictional library site used to test an agentic QA tool. The catalogue is on the home page (`/`) and the overdue-fine calculator is on `/fines`. All data is synthetic.

## Catalogue

- The home page lists five books, each with its title, its author and the number of copies available: The Silent Garden by Mara Quinn (2), River of Glass by Tomas Reyes (1), Atlas of Small Things by Ines Park (3), Night Trains by Colm Hart (0) and Paper Lanterns by Yuki Mori (4).

## Search

- The **Search by title** field narrows the list as the visitor types. It matches part of a title and ignores capitalisation. Example: "silent" finds The Silent Garden.
- When no title matches, the page shows "No books found".

## Borrowing

- **Borrow** puts the book in **My loans**, shows "Due in 14 days" next to it and lowers the number of copies available by one.
- A member can have at most 3 loans. A fourth borrow is refused with the message "Loan limit reached (3 books)".
- A book with no copies available cannot be borrowed: its button is disabled and reads "Unavailable".

## Returning

- **Return** removes the book from **My loans** and raises the number of copies available by one.

## Fines

- The fine for an overdue book is $0.25 for each day overdue. Example: 4 days overdue is $1.00.
- The fine never goes above $5.00. Example: 30 days overdue is $5.00.

## Privacy

- ShelfLife never shares member data with third parties.
