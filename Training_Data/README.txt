TRAINING DATA - Drawing Checking Automation
=============================================

Place engineering drawings (PDF, PNG, JPG) into the appropriate subfolder
based on the error type they contain. These samples will be used to train
and improve the error detection model.

FOLDER STRUCTURE
----------------
E1_Arrow_Inverse/         - Drawings with dimension alignment errors
E2_Center_Aligned/        - Drawings with missing/misaligned centre lines
E3_View_Alignment/        - Drawings with misaligned orthographic views
E4_Hole_Center_Alignment/ - Drawings with hole centre dimension issues
E5_Tolerance/             - Drawings with tolerance errors
E6_Bubble/                - Drawings with balloon/bubble annotation issues
E7_Decimal/               - Drawings with inconsistent decimal notation
E8_Delimiter/             - Drawings with wrong symbols/delimiters
E9_Sheet_Number_Missing/  - Drawings missing sheet numbers
E10_Name_Repeated/        - Drawings with duplicate/repeated labels
No_Error_Reference/       - Correct drawings (no errors) for reference

HOW TO USE
----------
1. Place drawings that contain a KNOWN error into the matching folder.
2. Each drawing should ideally contain only ONE type of error.
3. If a drawing has multiple errors, place a copy in each folder.
4. Include a mix of formats: PDF (preferred), PNG, JPG.
5. Aim for at least 10-20 samples per category.
6. The No_Error_Reference folder should contain correctly drafted
   drawings to serve as a baseline for comparison.

FILE NAMING CONVENTION (recommended)
-------------------------------------
  [source]_[brief_description].[ext]
  Example: project123_dim_not_centred.pdf
           clientA_missing_centre_line.png
