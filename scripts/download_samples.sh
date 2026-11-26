mkdir -p samples/invoices && cd samples/invoices
for f in AmazonWebServices AzureInterior FlipkartInvoice NetpresseInvoice QualityHosting \
         SammyMaystoneLinesTest coolblue1 coolblue2 free_fiber oyo saeco; do
  curl -sLO "https://raw.githubusercontent.com/invoice-x/invoice2data/master/tests/compare/$f.pdf"
  curl -sLO "https://raw.githubusercontent.com/invoice-x/invoice2data/master/tests/compare/$f.json"
done
cd ../..
